"""Restart-safe local driving metrics for one selected Stellantis device."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from statistics import median
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder import history as recorder_history
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .charge_resolution import (
    charge_samples_same_payload,
    charge_type_is_known,
    normalize_charge_type,
)
from .const import (
    CONF_BATTERY_CAPACITY_KWH,
    CONF_TANK_CAPACITY_L,
    CONF_VEHICLE_SLUG,
    DEFAULT_OPTIONS,
    DOMAIN,
    METRIC_CANONICAL_MILEAGE,
    METRIC_CURRENT_CHARGE_POWER,
    METRIC_CURRENT_TRIP_CONSUMPTION,
    METRIC_CURRENT_TRIP_ENERGY,
    METRIC_DISTANCE_SINCE_CHARGE,
    METRIC_LAST_CHARGE,
    METRIC_LAST_TRIP,
    METRIC_TRAILING_CONSUMPTION,
    METRIC_TRAILING_FUEL_CONSUMPTION,
    METRIC_REMAINING_BATTERY_ENERGY,
    METRIC_REMAINING_FUEL_LITERS,
    OPTION_HISTORY_HOURS,
)
from .consumption import (
    remaining_battery_energy as derive_remaining_battery_energy,
    remaining_fuel_liters as derive_remaining_fuel_liters,
    trailing_electric_consumption as derive_trailing_electric_consumption,
    trailing_fuel_consumption as derive_trailing_fuel_consumption,
)
from .distance import canonical_server_mileage, monotonic_mileage

_LOGGER = logging.getLogger(__name__)
_FINALIZE_DELAY = timedelta(minutes=5)
_CHARGE_FINALIZE_DELAY = timedelta(minutes=2)
_RETRY_DELAY = timedelta(minutes=2)
_WINDOW_KM = 500.0
_STORE_VERSION = 1
_MAX_CHARGE_SAMPLES = 720
_MIN_CHARGE_POWER_KW = 0.1
_MAX_CHARGE_POWER_KW = 250.0
_CHARGE_POWER_STALE_AFTER = timedelta(minutes=30)


class VehicleMetricsManager:
    """Derive local results without issuing any request to Stellantis."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry,
        entity_mapping: dict[str, str],
        capabilities: dict[str, bool] | None = None,
    ):
        self.hass = hass
        self.entry = entry
        self.mapping = entity_mapping
        self.capabilities = capabilities or {}
        slug = entry.data[CONF_VEHICLE_SLUG]
        self._store = Store(hass, _STORE_VERSION, f"{DOMAIN}_{slug}_metrics")
        self.data: dict[str, Any] = {
            "trips": [],
            "charges": [],
            "active_trip": None,
            "pending_trips": [],
            "active_charge": None,
            "charge_odometer_km": None,
            "charge_end_time": None,
            "charge_baseline_source": None,
            "last_trip": None,
            "last_charge": None,
            "current_charge_power_kw": None,
            "current_charge_power_source": None,
            "current_charge_power_source_time": None,
            "current_charge_power_observed_at": None,
            "current_charge_power_timestamp_source": None,
            "last_valid_battery_capacity_kwh": None,
            "canonical_mileage_km": None,
            "canonical_mileage_source": None,
            "canonical_mileage_source_time": None,
            "updated_at": None,
        }
        self._entities: list[Any] = []
        self._unsub: list[callable] = []
        self._cancel_trip_finalize: callable | None = None
        self._cancel_charge_finalize: callable | None = None
        self._cancel_charge_power_expiry: callable | None = None
        self.server_history = None

    def canonical_trips(self) -> list[dict[str, Any]]:
        """Return server trips only when ready, otherwise local rows."""
        history = self.server_history
        status = history.server_history_status() if history else {}
        if status.get("server_history_ready"):
            return history.data.get("trips", [])
        return self.data.get("trips", [])

    def canonical_charges(self) -> list[dict[str, Any]]:
        """Return server charges only when ready, otherwise local rows."""
        history = self.server_history
        status = history.server_history_status() if history else {}
        if status.get("server_history_ready"):
            return history.data.get("charges", [])
        return self.data.get("charges", [])

    def canonical_last_trip(self) -> dict[str, Any] | None:
        rows = self.canonical_trips()
        return rows[-1] if rows else self.data.get("last_trip")

    def canonical_last_charge(self) -> dict[str, Any] | None:
        rows = self.canonical_charges()
        return rows[-1] if rows else self.data.get("last_charge")

    def canonical_mileage(self) -> float | None:
        """Return the persistent monotonic package-owned odometer."""
        return self._as_float(self.data.get("canonical_mileage_km"))

    async def async_capture_canonical_mileage(
        self,
        candidate: Any,
        *,
        source: str,
        source_time: Any = None,
        max_forward_jump_km: float | None = 1000.0,
    ) -> bool:
        """Advance canonical mileage while rejecting rollback/unavailable noise."""
        current = self.canonical_mileage()
        updated = monotonic_mileage(
            current,
            candidate,
            max_forward_jump_km=max_forward_jump_km,
        )
        if updated is None or updated == current:
            return False
        self.data["canonical_mileage_km"] = updated
        self.data["canonical_mileage_source"] = source
        self.data["canonical_mileage_source_time"] = (
            source_time.isoformat() if isinstance(source_time, datetime) else source_time
        )
        await self._save_and_refresh()
        return True

    async def async_reconcile_canonical_mileage(self, trips: Any) -> bool:
        """Allow trustworthy canonical server-trip anchors to advance mileage."""
        anchor = canonical_server_mileage(trips)
        if not anchor:
            return False
        return await self.async_capture_canonical_mileage(
            anchor["mileage_km"],
            source="canonical_server_trip",
            source_time=anchor.get("source_time"),
            max_forward_jump_km=None,
        )

    async def async_initialize(self) -> None:
        """Restore state and subscribe to upstream state changes."""
        stored = await self._store.async_load()
        if isinstance(stored, dict):
            self.data.update(stored)
        evidence = getattr(self, "evidence_archive", None)
        if evidence:
            evidence.queue_store("metrics", self.data)
            await evidence.async_flush()
        if not isinstance(self.data.get("pending_trips"), list):
            self.data["pending_trips"] = []
        # v0.4.11 briefly imported historical Last trip states. They are not
        # a stable session stream: Recorder also persists restored values and
        # therefore cannot distinguish repeated equal-distance journeys. Drop
        # only those rows and retain all sessions observed by this package.
        legacy_trip_imports = [
            item
            for item in self.data.get("trips", [])
            if isinstance(item, dict) and item.get("source") == "upstream_history"
        ]
        if legacy_trip_imports:
            self.data["trips"] = [
                item
                for item in self.data.get("trips", [])
                if not isinstance(item, dict) or item.get("source") != "upstream_history"
            ]
            await self._save_and_refresh()
        self._normalise_trips()
        self._normalise_charges()
        await self._async_capture_capacity()
        await self.async_capture_canonical_mileage(
            self._number("mileage"),
            source="upstream_odometer",
        )

        watched = [
            self.mapping.get("engine"),
            self.mapping.get("battery_charging"),
            self.mapping.get("battery"),
            self.mapping.get("battery_capacity"),
            self.mapping.get("battery_residual"),
            self.mapping.get("mileage"),
            self.mapping.get("last_trip"),
            self.mapping.get("fuel"),
            self.mapping.get("fuel_autonomy"),
            self.mapping.get("fuel_consumption_total"),
        ]
        watched = [entity_id for entity_id in watched if entity_id]
        if watched:
            self._unsub.append(
                async_track_state_change_event(self.hass, watched, self._handle_state)
            )

        # Restore delayed drive completion after a Core restart. An ended drive
        # is kept separate from a later newly active drive.
        if self.data.get("active_trip") and self._is_off("engine"):
            await self._async_queue_active_trip_for_finalization()
        elif self._is_on("engine") and not self.data.get("active_trip"):
            await self.async_start_trip()
        if self.data.get("pending_trips"):
            self._schedule_finalize(_RETRY_DELAY)
        if self.data.get("active_charge") and self._is_off("battery_charging"):
            # Preserve an already persisted OFF boundary across a Core restart.
            # Older stores may not have one; in that case use the restored
            # charging entity's last_changed as the best local boundary.
            active_charge = self.data.get("active_charge")
            if isinstance(active_charge, dict) and not active_charge.get("end_candidate_time"):
                charging_entity = self.mapping.get("battery_charging")
                charging_state = self.hass.states.get(charging_entity) if charging_entity else None
                boundary = getattr(charging_state, "last_changed", None) or dt_util.utcnow()
                active_charge["end_candidate_time"] = boundary.isoformat()
                await self._save_and_refresh()
            await self.async_finish_charge()
        elif self._is_on("battery_charging"):
            if self.data.get("active_charge"):
                await self._async_clear_charge_end_candidate()
                if self.current_charge_power() is not None:
                    self._schedule_charge_power_expiry()
            else:
                await self.async_start_charge()

        # A fresh installation must not wait for the next journey or charge.
        # Reconcile only from Recorder data that the upstream integration has
        # already persisted; this never triggers a Stellantis request.
        if not self.data.get("charge_odometer_km"):
            self.hass.async_create_task(self._async_seed_from_recorder())

    async def async_shutdown(self) -> None:
        """Unsubscribe without changing any upstream state."""
        if self._cancel_trip_finalize:
            self._cancel_trip_finalize()
            self._cancel_trip_finalize = None
        if self._cancel_charge_finalize:
            self._cancel_charge_finalize()
            self._cancel_charge_finalize = None
        if self._cancel_charge_power_expiry:
            self._cancel_charge_power_expiry()
            self._cancel_charge_power_expiry = None
        for unsubscribe in self._unsub:
            unsubscribe()
        self._unsub.clear()

    def register_entity(self, entity: Any) -> None:
        self._entities.append(entity)

    @callback
    def _handle_state(self, event: Event) -> None:
        entity_id = event.data["entity_id"]
        old_state = event.data.get("old_state")
        new_state = event.data.get("new_state")
        if new_state is None:
            return
        if entity_id == self.mapping.get("engine"):
            if new_state.state == "on":
                self.hass.async_create_task(self.async_start_trip())
            elif new_state.state == "off" and old_state is not None and old_state.state == "on":
                self.hass.async_create_task(self._async_queue_active_trip_for_finalization())
        elif entity_id == self.mapping.get("battery_charging"):
            if new_state.state == "on":
                if self._cancel_charge_finalize:
                    self._cancel_charge_finalize()
                    self._cancel_charge_finalize = None
                if self.data.get("active_charge"):
                    self.hass.async_create_task(self._async_clear_charge_end_candidate())
                elif old_state is None or old_state.state != "on":
                    self.hass.async_create_task(self.async_start_charge())
            elif new_state.state == "off" and self.data.get("active_charge"):
                # Persist the first observed OFF boundary before debounce. The
                # upstream binary sensor may recover from unavailable directly
                # to off, so do not require the old state to have been on.
                self.hass.async_create_task(
                    self._async_mark_charge_end_candidate(new_state)
                )
        elif entity_id in {
            self.mapping.get("battery"),
            self.mapping.get("battery_residual"),
        } and self._is_on("battery_charging"):
            # Charge power can be derived from either a SOC step or a direct
            # residual-energy step. Some vehicles update residual kWh while
            # whole-percent SOC remains unchanged, so both entities must feed
            # the live charge sampler.
            trigger_metric = (
                "soc"
                if entity_id == self.mapping.get("battery")
                else "residual"
            )
            self.hass.async_create_task(
                self.async_track_charge_sample(trigger_metric=trigger_metric)
            )
        elif entity_id == self.mapping.get("battery_capacity"):
            self.hass.async_create_task(self._async_capture_capacity())
        elif entity_id == self.mapping.get("mileage"):
            self.hass.async_create_task(self.async_capture_pending_trip_mileage(new_state.state))
            self.hass.async_create_task(
                self.async_capture_canonical_mileage(
                    new_state.state,
                    source="upstream_odometer",
                    source_time=getattr(new_state, "last_updated", None),
                )
            )
        elif entity_id == self.mapping.get("last_trip"):
            self.hass.async_create_task(self.async_reconcile_pending_trip(new_state))
        elif entity_id in {
            self.mapping.get("battery"),
            self.mapping.get("battery_residual"),
            self.mapping.get("fuel"),
        }:
            for entity in self._entities:
                entity.async_write_ha_state()
        elif self.data.get("active_trip") and entity_id in {
            self.mapping.get("mileage"),
            self.mapping.get("fuel_autonomy"),
            self.mapping.get("fuel_consumption_total"),
        }:
            for entity in self._entities:
                entity.async_write_ha_state()

    async def async_start_trip(self) -> None:
        """Persist an ignition-on reference once per journey."""
        if self.data.get("active_trip"):
            return
        mileage = self._number("mileage")
        if mileage is None:
            _LOGGER.debug("Not starting local SV trip: mileage is unavailable")
            return
        capacity, capacity_source = self.battery_capacity()
        now = dt_util.utcnow()
        self.data["active_trip"] = {
            "start_time": now.isoformat(),
            "start_mileage": mileage,
            "start_soc": self._number("battery"),
            "start_fuel": self._number("fuel"),
            "start_fuel_range": self._number("fuel_autonomy"),
            "start_fuel_total": self._number("fuel_consumption_total"),
            "capacity_kwh": capacity,
            "capacity_source": capacity_source,
            "boundary_evidence": {"start": self._trip_boundary_evidence(now)},
        }
        await self._save_and_refresh()

    async def _async_queue_active_trip_for_finalization(self) -> None:
        """Keep an ended drive separate while waiting for its odometer value."""
        active = self.data.get("active_trip")
        if not isinstance(active, dict):
            return

        now = dt_util.utcnow()
        start_mileage = self._as_float(active.get("start_mileage"))
        mileage = self._number("mileage")
        active["end_time"] = now.isoformat()
        active["end_soc"] = self._number("battery")
        active["end_fuel"] = self._number("fuel")
        active["end_fuel_range"] = self._number("fuel_autonomy")
        active["end_fuel_total"] = self._number("fuel_consumption_total")
        boundary_evidence = active.setdefault("boundary_evidence", {})
        if isinstance(boundary_evidence, dict):
            boundary_evidence["end"] = self._trip_boundary_evidence(now)
        active["end_mileage"] = (
            mileage
            if mileage is not None and start_mileage is not None and mileage > start_mileage
            else None
        )
        self.data["pending_trips"] = [
            item for item in self.data.get("pending_trips", []) if isinstance(item, dict)
        ] + [active]
        self.data["active_trip"] = None
        await self._save_and_refresh()
        await self.async_finish_trip()
        if self.data.get("pending_trips"):
            self._schedule_finalize(_FINALIZE_DELAY)

    def _schedule_finalize(self, delay: timedelta) -> None:
        if not self.data.get("pending_trips"):
            return
        if self._cancel_trip_finalize:
            self._cancel_trip_finalize()
        self._cancel_trip_finalize = async_call_later(
            self.hass, delay, self._async_finish_trip_callback
        )

    @callback
    def _async_finish_trip_callback(self, _now) -> None:
        self._cancel_trip_finalize = None
        self.hass.async_create_task(self.async_finish_trip())

    async def async_finish_trip(self) -> None:
        """Finalise each ended drive only with its captured endpoint."""
        pending = [
            item for item in self.data.get("pending_trips", []) if isinstance(item, dict)
        ]
        if not pending:
            return

        remaining: list[dict[str, Any]] = []
        completed: list[dict[str, Any]] = []
        now = dt_util.utcnow()
        for candidate in pending:
            start_mileage = self._as_float(candidate.get("start_mileage"))
            end_mileage = self._as_float(candidate.get("end_mileage"))
            start_time = dt_util.parse_datetime(str(candidate.get("start_time") or "")) or now
            end_time = dt_util.parse_datetime(str(candidate.get("end_time") or "")) or now
            if end_mileage is None or start_mileage is None or end_mileage <= start_mileage:
                if now - end_time > timedelta(hours=24):
                    _LOGGER.warning("Discarding unresolved local SV trip candidate after 24 hours")
                else:
                    remaining.append(candidate)
                continue

            duration_seconds = max(1, int((end_time - start_time).total_seconds()))
            distance_km = round(end_mileage - start_mileage, 3)
            if distance_km > 1000 or duration_seconds > 24 * 3600:
                _LOGGER.warning("Discarding implausible local SV trip candidate")
                continue

            capacity = self._as_float(candidate.get("capacity_kwh"))
            start_soc = self._as_float(candidate.get("start_soc"))
            end_soc = self._as_float(candidate.get("end_soc"))
            energy_kwh = (
                round(max(0, start_soc - end_soc) * capacity / 100, 3)
                if capacity is not None and start_soc is not None and end_soc is not None
                else None
            )
            consumption = (
                round(energy_kwh / distance_km * 100, 2)
                if energy_kwh is not None and distance_km > 0
                else None
            )
            fuel_level_start = self._as_float(candidate.get("start_fuel"))
            fuel_level_end = self._as_float(candidate.get("end_fuel"))
            fuel_range_start = self._as_float(candidate.get("start_fuel_range"))
            fuel_range_end = self._as_float(candidate.get("end_fuel_range"))
            fuel_total_start = self._as_float(candidate.get("start_fuel_total"))
            fuel_total_end = self._as_float(candidate.get("end_fuel_total"))
            fuel_consumption_l = (
                round(fuel_total_end - fuel_total_start, 3)
                if fuel_total_start is not None
                and fuel_total_end is not None
                and fuel_total_end >= fuel_total_start
                else None
            )
            fuel_consumption_l_100km = (
                round(fuel_consumption_l / distance_km * 100, 2)
                if fuel_consumption_l is not None and distance_km > 0
                else None
            )
            electric_used = bool(
                (energy_kwh is not None and energy_kwh > 0)
                or (
                    start_soc is not None
                    and end_soc is not None
                    and end_soc < start_soc
                )
            )
            fuel_used = bool(
                (fuel_consumption_l is not None and fuel_consumption_l > 0)
                or (
                    fuel_level_start is not None
                    and fuel_level_end is not None
                    and fuel_level_end < fuel_level_start
                )
            )
            trip_type = (
                "hybrid" if electric_used and fuel_used
                else "ice" if fuel_used
                else "ev" if electric_used
                else "unknown"
            )
            completed.append({
                "id": end_time.isoformat(),
                "start_time": start_time.isoformat(),
                "end_time": end_time.isoformat(),
                "duration_seconds": duration_seconds,
                "duration": self._duration_text(duration_seconds),
                "distance_km": distance_km,
                "start_mileage": round(start_mileage, 3),
                "end_mileage": round(end_mileage, 3),
                "average_speed": round(distance_km / (duration_seconds / 3600), 1),
                "soc_start": start_soc,
                "soc_end": end_soc,
                "electric_range_start_km": self._trip_boundary_value(candidate, "start", "electric_range_km"),
                "electric_range_end_km": self._trip_boundary_value(candidate, "end", "electric_range_km"),
                "fuel_level_start": fuel_level_start,
                "fuel_level_end": fuel_level_end,
                "fuel_range_start_km": fuel_range_start,
                "fuel_range_end_km": fuel_range_end,
                "fuel_consumption_l": fuel_consumption_l,
                "fuel_consumption_l_100km": fuel_consumption_l_100km,
                "trip_type": trip_type,
                "capacity_kwh": round(capacity, 2) if capacity is not None else None,
                "capacity_source": candidate.get("capacity_source"),
                "boundary_evidence": candidate.get("boundary_evidence", {}),
                "energy_kwh": energy_kwh,
                "energy_per_100_km": consumption,
                "estimated": energy_kwh is not None,
            })

        self.data["pending_trips"] = remaining
        for trip in completed:
            self.data["trips"] = [
                item for item in self.data.get("trips", []) if item.get("id") != trip["id"]
            ] + [trip]
            self.data["last_trip"] = trip
        self._normalise_trips()
        await self._save_and_refresh()
        for trip in completed:
            self.hass.bus.async_fire(f"{DOMAIN}_trip_completed", trip)
        if remaining:
            self._schedule_finalize(_RETRY_DELAY)

    async def async_capture_pending_trip_mileage(self, state: str) -> None:
        """Assign an odometer update only to the most recent ended drive."""
        if self._is_on("engine"):
            return
        mileage = self._as_float(state)
        pending = [
            item for item in self.data.get("pending_trips", []) if isinstance(item, dict)
        ]
        if mileage is None or not pending:
            return
        candidate = pending[-1]
        start_mileage = self._as_float(candidate.get("start_mileage"))
        if start_mileage is None or mileage <= start_mileage:
            return
        candidate["end_mileage"] = mileage
        self.data["pending_trips"] = pending
        await self.async_finish_trip()

    async def async_reconcile_pending_trip(self, state: Any) -> None:
        """Use an upstream Last trip row to safely resolve delayed mileage."""
        attributes = getattr(state, "attributes", {}) or {}
        start_mileage = self._as_float(attributes.get("start_mileage"))
        distance = self._as_float(getattr(state, "state", None))
        if start_mileage is None or distance is None or distance <= 0:
            return
        for candidate in self.data.get("pending_trips", []):
            if not isinstance(candidate, dict):
                continue
            candidate_start = self._as_float(candidate.get("start_mileage"))
            if candidate_start is None or abs(candidate_start - start_mileage) > 0.1:
                continue
            candidate["end_mileage"] = round(start_mileage + distance, 3)
            await self.async_finish_trip()
            return

    async def async_start_charge(self) -> None:
        """Persist a charging baseline without making an API request."""
        if self.data.get("active_charge"):
            return
        now = dt_util.utcnow()
        first_sample = self._charge_sample()
        soc = first_sample.get("soc")
        location = self._current_position()
        initial_type = normalize_charge_type(first_sample.get("charge_type"))
        self.data["active_charge"] = {
            "start_time": now.isoformat(),
            "start_soc": soc,
            "soc_start_source": "charge_start" if soc is not None else None,
            "start_mileage": self._number("mileage"),
            "capacity_kwh": first_sample["capacity_kwh"],
            "capacity_source": first_sample.get("capacity_source"),
            "start_residual_kwh": first_sample.get("residual_kwh"),
            "residual_start_source": (
                "charge_start"
                if self._as_float(first_sample.get("residual_kwh")) is not None
                else None
            ),
            "charge_type": initial_type,
            "charge_type_source": (
                "charge_start" if charge_type_is_known(initial_type) else None
            ),
            "location": location,
            "location_source": "live_tracker" if location else None,
            "samples": (
                [first_sample]
                if soc is not None or first_sample.get("residual_kwh") is not None
                else []
            ),
        }
        self._clear_current_charge_power()
        await self._save_and_refresh()

    async def async_track_charge_sample(
        self, *, trigger_metric: str | None = None
    ) -> None:
        """Persist a raw charge sample and derive only defensible power."""
        active = self.data.get("active_charge")
        sample = self._charge_sample(trigger_metric=trigger_metric)
        soc = sample.get("soc")
        if not isinstance(active, dict) or soc is None or not self._is_on("battery_charging"):
            return
        samples = [item for item in active.get("samples", []) if isinstance(item, dict)]
        previous = samples[-1] if samples else None
        same_source_update = charge_samples_same_payload(previous, sample)

        # Session metadata is allowed to improve only while it is degraded.
        # A later sample is explicit fallback evidence, not a claim that the
        # value was measured at the physical charging edge.
        if active.get("start_soc") is None and soc is not None:
            active["start_soc"] = soc
            active["soc_start_source"] = "first_sample"
        if self._as_float(active.get("capacity_kwh")) is None:
            sample_capacity = self._as_float(sample.get("capacity_kwh"))
            if sample_capacity is not None and sample_capacity > 0:
                active["capacity_kwh"] = sample_capacity
                active["capacity_source"] = sample.get("capacity_source")
        if self._as_float(active.get("start_residual_kwh")) is None:
            sample_residual = self._as_float(sample.get("residual_kwh"))
            if sample_residual is not None:
                active["start_residual_kwh"] = sample_residual
                active["residual_start_source"] = "first_sample"
        if not charge_type_is_known(active.get("charge_type")):
            sample_type = normalize_charge_type(sample.get("charge_type"))
            if charge_type_is_known(sample_type):
                active["charge_type"] = sample_type
                active["charge_type_source"] = "sample"

        # One Stellantis payload fans out to several HA entities. The battery
        # entity may therefore fire before battery_residual even though both
        # belong to the same upstream timestamp. For a same-timestamp follow-up
        # compare against the preceding distinct sample, then merge the richer
        # values into the existing timeline point.
        reference = (
            samples[-2]
            if same_source_update and len(samples) >= 2
            else previous
        )
        previous_soc = self._as_float(reference.get("soc")) if reference else None
        previous_residual = (
            self._as_float(reference.get("residual_kwh")) if reference else None
        )
        residual = self._as_float(sample.get("residual_kwh"))
        power = None
        power_source = None
        power_time = None
        power_timestamp_source = None

        # Prefer direct residual-energy movement, but only when the residual
        # value itself advanced. A present-but-unchanged/coarsely quantized
        # residual value must not suppress the SOC fallback.
        residual_seconds, residual_time, residual_timestamp_source = (
            self._metric_delta_timing(reference, sample, "residual")
        )
        if (
            residual_seconds is not None
            and residual_seconds > 0
            and previous_residual is not None
            and residual is not None
            and residual > previous_residual
        ):
            candidate = (residual - previous_residual) * 3600 / residual_seconds
            if _MIN_CHARGE_POWER_KW <= candidate <= _MAX_CHARGE_POWER_KW:
                power = candidate
                power_source = "residual_energy_delta"
                power_time = residual_time
                power_timestamp_source = residual_timestamp_source

        # Fall back to whole-percent SOC only when residual energy did not
        # produce a defensible positive estimate. Time this delta exclusively
        # with the SOC entity's own timestamp.
        if power is None and previous_soc is not None and soc > previous_soc:
            soc_seconds, soc_time, soc_timestamp_source = self._metric_delta_timing(
                reference, sample, "soc", minimum_seconds=30
            )
            if soc_seconds is not None and soc_seconds > 30:
                capacity = (
                    self._as_float(sample.get("capacity_kwh"))
                    or self._as_float(active.get("capacity_kwh"))
                )
                if capacity is not None:
                    candidate = (
                        (soc - previous_soc) * capacity / 100 * 3600 / soc_seconds
                    )
                    if _MIN_CHARGE_POWER_KW <= candidate <= _MAX_CHARGE_POWER_KW:
                        power = candidate
                        power_source = "soc_delta"
                        power_time = soc_time
                        power_timestamp_source = soc_timestamp_source

        if power is not None and power_time is not None:
            rounded_power = round(power, 2)
            # Never persist/display an estimate that rounded down to an
            # apparent 0.0 kW. No estimate is more honest than fake zero.
            if rounded_power >= _MIN_CHARGE_POWER_KW:
                sample["derived_power_kw"] = rounded_power
                sample["power_source"] = power_source
                sample["power_source_time"] = power_time.isoformat()
                sample["power_observed_at"] = sample.get("received_at")
                sample["power_timestamp_source"] = power_timestamp_source
                self.data["current_charge_power_kw"] = rounded_power
                self.data["current_charge_power_source"] = power_source
                self.data["current_charge_power_source_time"] = power_time.isoformat()
                self.data["current_charge_power_observed_at"] = sample.get("received_at")
                self.data["current_charge_power_timestamp_source"] = (
                    power_timestamp_source
                )
                self._schedule_charge_power_expiry()

        if same_source_update:
            merged = dict(previous)
            merged.update(sample)
            merged["fanout_metrics"] = list(
                dict.fromkeys(
                    [
                        *(previous.get("fanout_metrics") or []),
                        previous.get("trigger_metric"),
                        sample.get("trigger_metric"),
                    ]
                )
            )
            merged["fanout_metrics"] = [
                value for value in merged["fanout_metrics"] if value
            ]
            # Do not erase a power result already derived by the first entity
            # update of this payload unless the follow-up derived a better one.
            if sample.get("derived_power_kw") is None and previous.get("derived_power_kw") is not None:
                merged["derived_power_kw"] = previous.get("derived_power_kw")
                merged["power_source"] = previous.get("power_source")
                merged["power_source_time"] = previous.get("power_source_time")
                merged["power_timestamp_source"] = previous.get("power_timestamp_source")
            samples[-1] = merged
        else:
            # Preserve repeated whole-percent SOC reports as raw timeline
            # points; only co-timestamp entity fan-out is merged above.
            samples.append(sample)
        evidence = getattr(self, "evidence_archive", None)
        if evidence:
            evidence.queue_row("local_charge_sample", active.get("id") or active.get("start_time") or "unkeyed", sample)
        active["samples"] = samples[-_MAX_CHARGE_SAMPLES:]
        await self._save_and_refresh()

    async def _async_mark_charge_end_candidate(self, state: Any) -> None:
        """Persist the first observed charging-OFF boundary before debounce."""
        active = self.data.get("active_charge")
        if not isinstance(active, dict):
            return
        if not active.get("end_candidate_time"):
            boundary = (
                getattr(state, "last_changed", None)
                or getattr(state, "last_updated", None)
                or dt_util.utcnow()
            )
            active["end_candidate_time"] = boundary.isoformat()
            await self._save_and_refresh()
        self._schedule_charge_finalize(_CHARGE_FINALIZE_DELAY)

    async def _async_clear_charge_end_candidate(self) -> None:
        """Cancel a transient OFF candidate when charging resumes."""
        active = self.data.get("active_charge")
        if not isinstance(active, dict) or not active.pop("end_candidate_time", None):
            return
        await self._save_and_refresh()

    def _schedule_charge_finalize(self, delay: timedelta) -> None:
        if not self.data.get("active_charge"):
            return
        if self._cancel_charge_finalize:
            self._cancel_charge_finalize()
        self._cancel_charge_finalize = async_call_later(
            self.hass, delay, self._async_finish_charge_callback
        )

    @callback
    def _async_finish_charge_callback(self, _now) -> None:
        self._cancel_charge_finalize = None
        self.hass.async_create_task(self.async_finish_charge())

    async def async_finish_charge(self) -> None:
        """Record one local, restart-safe result after an ended charge."""
        if self._is_on("battery_charging"):
            return
        active = self.data.get("active_charge")
        if not isinstance(active, dict):
            return
        start_time = dt_util.parse_datetime(str(active.get("start_time") or "")) or dt_util.utcnow()
        end_time = (
            dt_util.parse_datetime(str(active.get("end_candidate_time") or ""))
            or dt_util.utcnow()
        )
        if end_time <= start_time:
            end_time = dt_util.utcnow()
        duration_seconds = max(1, int((end_time - start_time).total_seconds()))
        if duration_seconds > 48 * 3600:
            _LOGGER.warning("Discarding implausible local SV charge candidate")
            self.data["active_charge"] = None
            self._clear_current_charge_power()
            await self._save_and_refresh()
            return
        samples = [item for item in active.get("samples", []) if isinstance(item, dict)]
        capacity = self._as_float(active.get("capacity_kwh"))
        if capacity is None:
            capacity = next(
                (
                    value
                    for item in samples
                    if (value := self._as_float(item.get("capacity_kwh"))) is not None
                    and value > 0
                ),
                None,
            )

        start_soc = self._as_float(active.get("start_soc"))
        soc_start_source = active.get("soc_start_source")
        if start_soc is None:
            start_soc = next(
                (
                    value
                    for item in samples
                    if (value := self._as_float(item.get("soc"))) is not None
                ),
                None,
            )
            if start_soc is not None:
                soc_start_source = "first_sample"

        end_soc = self._number("battery")
        soc_end_source = "charge_end" if end_soc is not None else None
        if end_soc is None:
            end_soc = next(
                (
                    value
                    for item in reversed(samples)
                    if (value := self._as_float(item.get("soc"))) is not None
                ),
                None,
            )
            if end_soc is not None:
                soc_end_source = "last_sample"

        start_residual = self._as_float(active.get("start_residual_kwh"))
        residual_start_source = active.get("residual_start_source")
        if start_residual is None:
            start_residual = next(
                (
                    value
                    for item in samples
                    if (value := self._as_float(item.get("residual_kwh"))) is not None
                ),
                None,
            )
            if start_residual is not None:
                residual_start_source = "first_sample"
        end_residual = self._number("battery_residual")
        residual_end_source = "charge_end" if end_residual is not None else None
        if end_residual is None:
            end_residual = next(
                (
                    value
                    for item in reversed(samples)
                    if (value := self._as_float(item.get("residual_kwh"))) is not None
                ),
                None,
            )
            if end_residual is not None:
                residual_end_source = "last_sample"

        charge_type = normalize_charge_type(active.get("charge_type"))
        charge_type_source = active.get("charge_type_source")
        if not charge_type_is_known(charge_type):
            for item in samples:
                candidate_type = normalize_charge_type(item.get("charge_type"))
                if charge_type_is_known(candidate_type):
                    charge_type = candidate_type
                    charge_type_source = "sample"
                    break
        residual_energy = (
            round(max(0, end_residual - start_residual), 3)
            if start_residual is not None and end_residual is not None
            else None
        )
        soc_energy = (
            round(max(0, end_soc - start_soc) * capacity / 100, 3)
            if capacity is not None and start_soc is not None and end_soc is not None
            else None
        )
        if residual_energy is not None:
            energy_kwh = residual_energy
            energy_source = (
                "residual_energy_delta"
                if residual_start_source == "charge_start"
                and residual_end_source == "charge_end"
                else "residual_energy_delta_sample_boundary"
            )
        elif soc_energy is not None:
            energy_kwh = soc_energy
            energy_source = (
                "soc_delta"
                if soc_start_source == "charge_start"
                and soc_end_source == "charge_end"
                else "soc_delta_sample_boundary"
            )
        else:
            energy_kwh = None
            energy_source = None
        powers = [self._as_float(item.get("derived_power_kw", item.get("power_kw"))) for item in samples]
        powers = [power for power in powers if power is not None]
        average_power = round(energy_kwh * 3600 / duration_seconds, 2) if energy_kwh is not None else None
        maximum_power = round(max(powers), 2) if powers else None
        quality_flags: list[str] = []
        if (
            maximum_power is not None
            and average_power is not None
            and maximum_power < average_power
        ):
            maximum_power = None
            quality_flags.append("estimated_max_below_average_suppressed")
        power_sources = {item.get("power_source") for item in samples if item.get("power_source")}
        timestamp_sources = [item.get("timestamp_source") for item in samples]
        charge = {
            "id": end_time.isoformat(),
            "start_time": start_time.isoformat(),
            "end_time": end_time.isoformat(),
            "duration_seconds": duration_seconds,
            "duration": self._duration_text(duration_seconds),
            "soc_start": start_soc,
            "soc_start_source": soc_start_source,
            "soc_end": end_soc,
            "soc_end_source": soc_end_source,
            "capacity_kwh": round(capacity, 2) if capacity is not None else None,
            "capacity_source": active.get("capacity_source"),
            "energy_kwh": energy_kwh,
            "energy_source": energy_source,
            "energy_partial": bool(
                energy_source and energy_source.endswith("_sample_boundary")
            ),
            "residual_start_source": residual_start_source,
            "residual_end_source": residual_end_source,
            "average_power_kw": average_power,
            "maximum_power_kw": maximum_power,
            "minimum_power_kw": round(min(powers), 2) if powers else None,
            "median_power_kw": round(median(powers), 2) if powers else None,
            "maximum_power_kw_estimated": True,
            "power_estimated": energy_kwh is not None,
            "power_source": next(iter(power_sources)) if len(power_sources) == 1 else "mixed" if power_sources else None,
            "charge_type": charge_type,
            "charge_type_source": charge_type_source,
            "quality_flags": quality_flags,
            "location": active.get("location"),
            "location_source": active.get("location_source"),
            # Persist the observed SOC timeline as well.  The points remain
            # coarse (whole-percent SOC), but they are the only source for a
            # restart-safe, battery-side curve when Recorder later expires.
            "samples": samples,
            "sample_count": len(samples),
            "source_timestamp_count": timestamp_sources.count("stellantis"),
            "ha_fallback_timestamp_count": timestamp_sources.count("home_assistant"),
            "estimated": energy_kwh is not None,
        }
        self.data["charges"] = [
            item for item in self.data.get("charges", []) if item.get("id") != charge["id"]
        ] + [charge]
        self.data["last_charge"] = charge
        self.data["active_charge"] = None
        self._clear_current_charge_power()
        mileage = self._number("mileage")
        if mileage is not None:
            self.data["charge_odometer_km"] = round(mileage, 3)
            self.data["charge_end_time"] = end_time.isoformat()
            self.data["charge_baseline_source"] = "locally_observed_charge"
        self._normalise_charges()
        await self._save_and_refresh()
        self.hass.bus.async_fire(f"{DOMAIN}_charge_completed", charge)

    def current_trip_energy(self) -> float | None:
        if not self.capabilities.get("electric_trip_metrics", bool(self.mapping.get("battery"))):
            return None
        active = self.data.get("active_trip")
        if not isinstance(active, dict):
            return None
        start_soc = self._as_float(active.get("start_soc"))
        current_soc = self._number("battery")
        capacity = self._as_float(active.get("capacity_kwh"))
        if start_soc is None or current_soc is None or capacity is None:
            return None
        return round(max(0, start_soc - current_soc) * capacity / 100, 3)

    def current_trip_consumption(self) -> float | None:
        """Return live battery-side trip consumption only with usable distance."""
        energy = self.current_trip_energy()
        active = self.data.get("active_trip")
        if energy is None or not isinstance(active, dict):
            return None
        start_mileage = self._as_float(active.get("start_mileage"))
        mileage = self._number("mileage")
        if start_mileage is None or mileage is None:
            return None
        distance = mileage - start_mileage
        if distance <= 0.1:
            return None
        return round(energy / distance * 100, 2)

    def _clear_current_charge_power(self) -> None:
        self.data["current_charge_power_kw"] = None
        self.data["current_charge_power_source"] = None
        self.data["current_charge_power_source_time"] = None
        self.data["current_charge_power_observed_at"] = None
        self.data["current_charge_power_timestamp_source"] = None
        if self._cancel_charge_power_expiry:
            self._cancel_charge_power_expiry()
            self._cancel_charge_power_expiry = None

    def _charge_power_age_seconds(self) -> float | None:
        source_time = self._parse_sample_timestamp(
            self.data.get("current_charge_power_observed_at")
            or self.data.get("current_charge_power_source_time")
        )
        if source_time is None:
            return None
        try:
            return max(0.0, dt_util.utcnow().timestamp() - source_time.timestamp())
        except (OSError, OverflowError, ValueError):
            return None

    def _schedule_charge_power_expiry(self) -> None:
        if self._cancel_charge_power_expiry:
            self._cancel_charge_power_expiry()
            self._cancel_charge_power_expiry = None
        age = self._charge_power_age_seconds()
        if age is None:
            return
        remaining = _CHARGE_POWER_STALE_AFTER.total_seconds() - age
        if remaining <= 0:
            for entity in self._entities:
                entity.async_write_ha_state()
            return
        self._cancel_charge_power_expiry = async_call_later(
            self.hass,
            timedelta(seconds=max(1.0, remaining)),
            self._expire_charge_power,
        )

    @callback
    def _expire_charge_power(self, _now) -> None:
        self._cancel_charge_power_expiry = None
        for entity in self._entities:
            entity.async_write_ha_state()

    def current_charge_power(self) -> float | None:
        value = self._as_float(self.data.get("current_charge_power_kw"))
        age = self._charge_power_age_seconds()
        if (
            value is None
            or value < _MIN_CHARGE_POWER_KW
            or value > _MAX_CHARGE_POWER_KW
            or age is None
            or age > _CHARGE_POWER_STALE_AFTER.total_seconds()
        ):
            return None
        return value

    def current_charge_power_provenance(self) -> dict[str, Any]:
        age = self._charge_power_age_seconds()
        value = self.current_charge_power()
        return {
            "estimated": True,
            "power_source": self.data.get("current_charge_power_source"),
            "source_time": self.data.get("current_charge_power_source_time"),
            "observed_at": self.data.get("current_charge_power_observed_at"),
            "timestamp_source": self.data.get(
                "current_charge_power_timestamp_source"
            ),
            "sample_age_seconds": round(age, 1) if age is not None else None,
            "fresh": value is not None,
            "minimum_display_power_kw": _MIN_CHARGE_POWER_KW,
            "stale_after_seconds": int(_CHARGE_POWER_STALE_AFTER.total_seconds()),
        }

    def trailing_consumption(self) -> dict[str, Any]:
        if not self.capabilities.get("electric_trip_metrics", bool(self.mapping.get("battery"))):
            return {
                "value": None,
                "distance_km": 0.0,
                "energy_kwh": 0.0,
                "trip_count": 0,
                "complete": False,
            }

        # Preserve the established BEV behaviour. Dual-Energy/PHEV vehicles
        # are stricter because their trip SOC can move independently of
        # external charging and coarse SOC-derived energy is not a defensible
        # basis for a "500 km" average. They require direct Stellantis trip
        # energy plus substantial coverage of the latest physical driving
        # window; otherwise the dashboard deliberately shows no value.
        dual_energy = self.capabilities.get(
            "fuel_metrics", bool(self.mapping.get("fuel"))
        )
        return derive_trailing_electric_consumption(
            self.canonical_trips(),
            window_km=_WINDOW_KM,
            strict_direct=dual_energy,
            minimum_coverage_ratio=0.8,
            minimum_trusted_distance_km=100.0,
            minimum_trusted_trip_count=3,
        )

    def trailing_fuel_consumption(self) -> dict[str, Any]:
        """Return completed-trip fuel consumption over up to the latest 500 km."""
        if not self.capabilities.get("fuel_metrics", bool(self.mapping.get("fuel"))):
            return {
                "value": None,
                "distance_km": 0.0,
                "fuel_liters": 0.0,
                "trip_count": 0,
                "complete": False,
            }
        return derive_trailing_fuel_consumption(
            self.canonical_trips(),
            window_km=_WINDOW_KM,
        )

    def remaining_battery_energy(self) -> dict[str, Any]:
        """Return current usable battery energy with explicit provenance."""
        if not self.capabilities.get("electric_energy", bool(self.mapping.get("battery"))):
            return {
                "value": None,
                "soc_percent": None,
                "capacity_kwh": None,
                "capacity_source": None,
                "source": None,
                "estimated": False,
            }
        capacity, capacity_source = self.battery_capacity()
        return derive_remaining_battery_energy(
            residual_kwh=self._number("battery_residual"),
            soc_percent=self._number("battery"),
            capacity_kwh=capacity,
            capacity_source=capacity_source,
        )

    def remaining_fuel_liters(self) -> dict[str, Any]:
        """Estimate current fuel volume from configured tank capacity and level."""
        if not self.capabilities.get("fuel_metrics", bool(self.mapping.get("fuel"))):
            return {
                "value": None,
                "fuel_level_percent": None,
                "tank_capacity_l": None,
                "source": None,
                "estimated": True,
            }
        return derive_remaining_fuel_liters(
            fuel_level_percent=self._number("fuel"),
            tank_capacity_l=self._as_float(self.entry.data.get(CONF_TANK_CAPACITY_L)),
        )

    def distance_since_charge(self) -> float | None:
        if not self.capabilities.get("charge_history", bool(self.mapping.get("battery_charging"))):
            return None
        baseline = self._as_float(self.data.get("charge_odometer_km"))
        mileage = self._number("mileage")
        if baseline is None or mileage is None:
            return None
        return round(max(0, mileage - baseline), 2)

    def battery_capacity(self) -> tuple[float | None, str | None]:
        """Return capacity and provenance without inventing a vehicle default."""
        if not self.capabilities.get("battery_capacity", bool(self.mapping.get("battery"))):
            return None, None
        current = self._number("battery_capacity")
        if current is not None and current > 0:
            return round(current, 3), "api"

        stored = self._as_float(self.data.get("last_valid_battery_capacity_kwh"))
        if stored is not None and stored > 0:
            return round(stored, 3), "last_api"

        configured = self._as_float(self.entry.data.get(CONF_BATTERY_CAPACITY_KWH))
        if configured is not None and configured > 0:
            return round(configured, 3), "configured"

        return None, None

    async def _async_capture_capacity(self) -> None:
        """Persist only a valid upstream/API capacity for later temporary gaps."""
        if not self.capabilities.get("battery_capacity", bool(self.mapping.get("battery"))):
            return
        current = self._number("battery_capacity")
        if current is None or current <= 0:
            return
        current = round(current, 3)
        if self._as_float(self.data.get("last_valid_battery_capacity_kwh")) == current:
            return
        self.data["last_valid_battery_capacity_kwh"] = current
        await self._save_and_refresh()

    async def _async_seed_from_recorder(self) -> None:
        """Backfill safe local baselines from already-recorded upstream data.

        The Stellantis integration retains a timestamp for the latest charge
        and a completed-trip row.  Their meaning is useful after a restart or
        package installation, but it is intentionally kept separate from the
        richer sessions observed live by this package.
        """
        if self._is_on("battery_charging"):
            return
        end = dt_util.utcnow()
        start = end - timedelta(hours=self._history_hours())

        await self._async_seed_charge_baseline(start, end)

    async def _async_seed_charge_baseline(self, start, end) -> None:
        """Recover the latest charge boundary from upstream plus Recorder."""
        last_charge_entity = self.mapping.get("last_charge")
        last_charge_state = self.hass.states.get(last_charge_entity) if last_charge_entity else None
        charge_end = dt_util.parse_datetime(last_charge_state.state) if last_charge_state else None
        if charge_end is None or charge_end < start or charge_end > end + timedelta(minutes=5):
            return

        stored_end = dt_util.parse_datetime(str(self.data.get("charge_end_time") or ""))
        if (
            self._as_float(self.data.get("charge_odometer_km")) is not None
            and stored_end is not None
            and stored_end >= charge_end
        ):
            return

        mileage_entity = self.mapping.get("mileage")
        if not mileage_entity:
            return
        try:
            # Include the state at the query boundary: mileage often changes
            # only after a later drive, while the last known value at charge
            # completion is exactly the desired baseline.
            mileage_history = await self._async_get_history(
                mileage_entity,
                charge_end - timedelta(minutes=2),
                charge_end + timedelta(minutes=15),
                significant_changes_only=False,
            )
        except Exception as err:  # Recorder remains optional for live use.
            _LOGGER.debug("Could not seed SV charge baseline from Recorder: %s", err)
            return

        before_end = []
        for state in mileage_history:
            state_time = self._history_timestamp(state)
            if state_time is not None and state_time <= charge_end:
                before_end.append(state)
        candidates = before_end or mileage_history[:1]
        if not candidates:
            return
        odometer = self._as_float(self._history_value(candidates[-1]))
        if odometer is None or odometer < 0:
            return

        self.data["charge_odometer_km"] = round(odometer, 3)
        self.data["charge_end_time"] = charge_end.isoformat()
        self.data["charge_baseline_source"] = "upstream_last_charge_recorder"
        await self._save_and_refresh()
        _LOGGER.info("Seeded SV charge baseline at %.3f km", odometer)

    async def _async_get_history(
        self, entity_id: str, start, end, *, significant_changes_only: bool = True
    ) -> list[Any]:
        """Read a bounded Recorder history without blocking the event loop."""
        history = await get_instance(self.hass).async_add_executor_job(
            recorder_history.get_significant_states,
            self.hass,
            start,
            end,
            [entity_id],
            None,
            True,
            significant_changes_only,
        )
        return history.get(entity_id, [])

    def _history_hours(self) -> int:
        try:
            configured = int(
                self.entry.options.get(
                    OPTION_HISTORY_HOURS, DEFAULT_OPTIONS[OPTION_HISTORY_HOURS]
                )
            )
        except (TypeError, ValueError):
            configured = DEFAULT_OPTIONS[OPTION_HISTORY_HOURS]
        return max(24, min(configured, 24 * 90))

    @staticmethod
    def _history_value(state: Any) -> Any:
        return state.state if hasattr(state, "state") else state.get("state")

    @staticmethod
    def _history_timestamp(state: Any) -> datetime | None:
        value = state.last_updated if hasattr(state, "last_updated") else state.get("last_updated")
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            return dt_util.parse_datetime(value)
        return None

    async def _save_and_refresh(self) -> None:
        self.data["updated_at"] = dt_util.utcnow().isoformat()
        await self._store.async_save(self.data)
        evidence = getattr(self, "evidence_archive", None)
        if evidence:
            await evidence.async_flush()
        for entity in self._entities:
            entity.async_write_ha_state()

    def _normalise_trips(self) -> None:
        trips = [item for item in self.data.get("trips", []) if isinstance(item, dict)]
        trips.sort(key=lambda item: str(item.get("end_time") or item.get("id") or ""))
        evidence = getattr(self, "evidence_archive", None)
        if evidence:
            evidence.queue_store("metrics", {"trips": trips})
        # Keep the bounded live working set; all original rows are journaled.
        self.data["trips"] = trips[-250:]

    def _normalise_charges(self) -> None:
        charges = [item for item in self.data.get("charges", []) if isinstance(item, dict)]
        charges.sort(key=lambda item: str(item.get("end_time") or item.get("id") or ""))
        evidence = getattr(self, "evidence_archive", None)
        if evidence:
            evidence.queue_store("metrics", {"charges": charges})
        self.data["charges"] = charges[-250:]

    def _number(self, mapping_key: str) -> float | None:
        entity_id = self.mapping.get(mapping_key)
        state = self.hass.states.get(entity_id) if entity_id else None
        return self._as_float(state.state if state else None)

    def _trip_boundary_evidence(self, captured_at: datetime) -> dict[str, dict[str, Any]]:
        """Persist mapped numeric values with per-entity source and HA times."""
        mapping_keys = {
            "soc": "battery",
            "electric_range_km": "autonomy",
            "fuel_level": "fuel",
            "fuel_range_km": "fuel_autonomy",
            "fuel_consumption_total": "fuel_consumption_total",
            "residual_energy_kwh": "battery_residual",
        }
        evidence: dict[str, dict[str, Any]] = {}
        for field, mapping_key in mapping_keys.items():
            entity_id = self.mapping.get(mapping_key)
            state = self.hass.states.get(entity_id) if entity_id else None
            value = self._as_float(state.state if state else None)
            if value is None:
                continue
            source_time, timestamp_source = self._entity_sample_time(state, captured_at)
            ha_time = getattr(state, "last_updated", None)
            evidence[field] = {
                "value": value,
                "source_time": source_time.isoformat(),
                "timestamp_source": timestamp_source,
                "ha_time": ha_time.isoformat() if isinstance(ha_time, datetime) else None,
                "captured_at": captured_at.isoformat(),
            }
        capacity, capacity_source = self.battery_capacity()
        if capacity is not None:
            evidence["capacity_kwh"] = {
                "value": capacity,
                "source": capacity_source,
                "captured_at": captured_at.isoformat(),
            }
        return evidence

    @staticmethod
    def _trip_boundary_value(candidate: dict[str, Any], edge: str, field: str) -> float | None:
        boundary = candidate.get("boundary_evidence")
        observation = boundary.get(edge, {}).get(field) if isinstance(boundary, dict) else None
        if isinstance(observation, dict):
            try:
                return float(observation.get("value"))
            except (TypeError, ValueError):
                return None
        if field == "electric_range_km":
            return None
        legacy_key = {
            "soc": "start_soc" if edge == "start" else "end_soc",
            "fuel_level": "start_fuel" if edge == "start" else "end_fuel",
            "fuel_range_km": "start_fuel_range" if edge == "start" else "end_fuel_range",
            "fuel_consumption_total": "start_fuel_total" if edge == "start" else "end_fuel_total",
        }.get(field)
        try:
            return float(candidate.get(legacy_key)) if legacy_key else None
        except (TypeError, ValueError):
            return None

    def _charge_sample(
        self, *, trigger_metric: str | None = None
    ) -> dict[str, Any]:
        """Capture metric-specific timestamps and unmodified upstream values."""
        received_at = dt_util.utcnow()
        battery_entity = self.mapping.get("battery")
        residual_entity = self.mapping.get("battery_residual")
        state = self.hass.states.get(battery_entity) if battery_entity else None
        residual_state = (
            self.hass.states.get(residual_entity) if residual_entity else None
        )

        soc_time, soc_timestamp_source = self._entity_sample_time(
            state, received_at
        )
        residual_time, residual_timestamp_source = self._entity_sample_time(
            residual_state, received_at
        )
        soc_ha_time = (
            state.last_updated
            if state is not None and isinstance(state.last_updated, datetime)
            else received_at
        )
        residual_ha_time = (
            residual_state.last_updated
            if residual_state is not None and isinstance(residual_state.last_updated, datetime)
            else received_at
        )

        # Keep one aggregate timestamp for timeline/backward compatibility, but
        # never use it to time a delta from a different metric. Provenance still
        # outranks HA receipt time for the aggregate sample timestamp.
        timed_candidates = [
            (soc_time, soc_timestamp_source),
            (residual_time, residual_timestamp_source),
        ]
        upstream_candidates = [
            item for item in timed_candidates if item[1] == "stellantis"
        ]
        ha_candidates = [
            item for item in timed_candidates if item[1] == "home_assistant"
        ]
        if upstream_candidates:
            source_time, timestamp_source = max(
                upstream_candidates, key=lambda item: item[0]
            )
        elif ha_candidates:
            source_time, timestamp_source = max(
                ha_candidates, key=lambda item: item[0]
            )
        else:
            source_time = received_at
            timestamp_source = "received_at"

        capacity, capacity_source = self.battery_capacity()
        return {
            "source_time": source_time.isoformat(),
            "received_at": received_at.isoformat(),
            "timestamp_source": timestamp_source,
            "trigger_metric": trigger_metric,
            "fanout_metrics": [trigger_metric] if trigger_metric else [],
            # Compatibility bridge for older stores/tools that used `time`.
            "time": source_time.isoformat(),
            "soc": self._as_float(state.state if state else None),
            "soc_source_time": soc_time.isoformat(),
            "soc_timestamp_source": soc_timestamp_source,
            "soc_ha_time": soc_ha_time.isoformat(),
            "capacity_kwh": capacity,
            "capacity_source": capacity_source,
            "residual_kwh": self._as_float(
                residual_state.state if residual_state else None
            ),
            "residual_source_time": residual_time.isoformat(),
            "residual_timestamp_source": residual_timestamp_source,
            "residual_ha_time": residual_ha_time.isoformat(),
            # Upstream battery_charging_rate is km/h, not kW. Keep the raw
            # value in the session timeline but never expose it as charge power.
            "charging_rate_kmh": self._number("battery_charging_rate"),
            "charge_type": self._state("battery_charging_type") or "Unknown",
            "derived_power_kw": None,
            "power_source": None,
            "power_source_time": None,
            "power_timestamp_source": None,
        }

    def _entity_sample_time(
        self, state: Any, received_at: datetime
    ) -> tuple[datetime, str]:
        """Return one entity's own source timestamp with HA as fallback."""
        attributes = getattr(state, "attributes", {}) or {}
        for key in ("Last updated", "last_updated", "updatedAt", "updated_at"):
            source = self._parse_sample_timestamp(attributes.get(key))
            if source is not None:
                return source, "stellantis"
        fallback = getattr(state, "last_updated", None) if state is not None else None
        if isinstance(fallback, datetime):
            return fallback, "home_assistant"
        return received_at, "received_at"

    @staticmethod
    def _parse_sample_timestamp(value: Any) -> datetime | None:
        if isinstance(value, datetime):
            return value
        if value is None:
            return None
        return dt_util.parse_datetime(str(value))

    def _sample_time(self, sample: dict[str, Any]) -> datetime | None:
        return self._parse_sample_timestamp(sample.get("source_time") or sample.get("time"))

    def _sample_metric_time(
        self, sample: dict[str, Any] | None, metric: str
    ) -> datetime | None:
        if not isinstance(sample, dict):
            return None
        return self._parse_sample_timestamp(
            sample.get(f"{metric}_source_time")
            or sample.get("source_time")
            or sample.get("time")
        )

    def _metric_delta_timing(
        self,
        previous: dict[str, Any] | None,
        current: dict[str, Any],
        metric: str,
        *,
        minimum_seconds: float = 0,
    ) -> tuple[float | None, datetime | None, str | None]:
        """Time one metric delta, falling back only when source time is stale.

        Stellantis payload timestamps remain authoritative when they advance.
        Some vehicles, however, emit a changed SOC/residual value while keeping
        the metric's source timestamp unchanged. In that case the HA state
        timestamp is the only defensible elapsed-time observation and prevents a
        real charge step from being discarded as an untimed delta.
        """
        previous_time = self._sample_metric_time(previous, metric)
        current_time = self._sample_metric_time(current, metric)
        seconds = (
            (current_time - previous_time).total_seconds()
            if previous_time and current_time
            else None
        )
        timestamp_source = current.get(f"{metric}_timestamp_source")
        if seconds is not None and seconds > minimum_seconds:
            return seconds, current_time, timestamp_source

        previous_ha = self._parse_sample_timestamp(
            previous.get(f"{metric}_ha_time") if isinstance(previous, dict) else None
        )
        current_ha = self._parse_sample_timestamp(current.get(f"{metric}_ha_time"))
        ha_seconds = (
            (current_ha - previous_ha).total_seconds()
            if previous_ha and current_ha
            else None
        )
        if ha_seconds is not None and ha_seconds > minimum_seconds:
            return ha_seconds, current_ha, "home_assistant_fallback"

        return seconds, current_time, timestamp_source

    def _capacity(self) -> float | None:
        """Compatibility helper for existing callers; never invent a default."""
        return self.battery_capacity()[0]

    def _current_position(self) -> dict[str, Any] | None:
        """Capture a live tracker point when the selected device exposes it.

        This is optional enrichment for matching a live charge to a later
        server parking window.  It is deliberately stored as coordinates only
        and never reverse-geocoded here.
        """
        entity_id = self.mapping.get("vehicle")
        state = self.hass.states.get(entity_id) if entity_id else None
        attributes = getattr(state, "attributes", {}) or {}
        try:
            latitude = float(attributes.get("latitude"))
            longitude = float(attributes.get("longitude"))
        except (TypeError, ValueError):
            return None
        if state is None or state.state in ("unknown","unavailable") or not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            return None
        # The HA update timestamp is NOT a GNSS fix timestamp. Persist the
        # provenance explicitly so consumers can evaluate freshness.
        return {"geometry": {"coordinates": [longitude, latitude]},
                "observed_at": state.last_updated.isoformat(),
                "timestamp_kind": "ha_state_update",
                "accuracy_m": self._as_float(attributes.get("gps_accuracy"))}

    def _is_on(self, mapping_key: str) -> bool:
        entity_id = self.mapping.get(mapping_key)
        return bool(entity_id and self.hass.states.is_state(entity_id, "on"))

    def _is_off(self, mapping_key: str) -> bool:
        entity_id = self.mapping.get(mapping_key)
        return bool(entity_id and self.hass.states.is_state(entity_id, "off"))

    def _state(self, mapping_key: str) -> str | None:
        entity_id = self.mapping.get(mapping_key)
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None or state.state in {"unknown", "unavailable", "none", ""}:
            return None
        return state.state

    @staticmethod
    def _as_float(value: Any) -> float | None:
        try:
            if isinstance(value, str):
                # Native Stellantis result attributes include values such as
                # "558.0 km" and "41.62 km/h".  Their numeric prefix is the
                # documented value; live sensor states remain plain numbers.
                value = value.replace(",", ".").strip().split(maxsplit=1)[0]
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _duration_text(seconds: int) -> str:
        hours, remainder = divmod(seconds, 3600)
        return f"{hours}:{remainder // 60:02d} h"


METRIC_INFO = {
    METRIC_TRAILING_CONSUMPTION: "trailing_consumption",
    METRIC_CANONICAL_MILEAGE: "canonical_mileage",
    METRIC_DISTANCE_SINCE_CHARGE: "distance_since_charge",
    METRIC_CURRENT_TRIP_ENERGY: "current_trip_energy",
    METRIC_CURRENT_TRIP_CONSUMPTION: "current_trip_consumption",
    METRIC_LAST_TRIP: "last_trip",
    METRIC_CURRENT_CHARGE_POWER: "current_charge_power",
    METRIC_LAST_CHARGE: "last_charge",
}
