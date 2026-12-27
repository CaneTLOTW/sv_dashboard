"""Canonical SV trip and charge history.

Server trips provide historical completeness.  Locally observed charge sessions
provide the accurate on/off boundaries and SOC samples that the trip API does
not expose.  This module combines both without ever turning a parking window
into a charging duration.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging
import math
import sqlite3
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder import history as recorder_history
from homeassistant.helpers.storage import Store
from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from .charge_resolution import (
    merge_charge_evidence,
    merge_charge_samples,
    confirmed_plug_windows,
    merge_plug_window_archive,
    plug_windows_without_driving,
    normalize_charge_type,
    same_physical_charge,
)
from .const import (
    CONF_VEHICLE_SLUG,
    DEFAULT_OPTIONS,
    DOMAIN,
    OPTION_HISTORY_HOURS,
    UPSTREAM_DOMAIN,
)
from .charge_policy import allow_soc_only_charge_reconstruction
from .monthly_statistics import celsius, eligible_trip, instant, interval_key, monthly_consumption, observe_trip_temperatures, range_calibration, trip_interval
from .statistics_archive import (
    merge_observations, read_local_trip_evidence, read_statistics_observations,
    read_statistics_snapshot, write_statistics_snapshot,
)
from .trip_repair import (
    local_trip_backfill_quality, partition_replayed_trips, repair_trip_odometer_continuity,
    recover_local_odometer_gaps,
)
from .trip_speed import resolve_trip_speed
from .trip_field_resolution import local_range_trip_rows, resolve_canonical_trip_fields
from .entity_identity import vehicle_vin
from .history_archive import empty_trip_archive, merge_trip_versions, archive_rows
from .evidence_archive import read_trip_recoveries
from .history_reconcile import (
    AUTO_RECONCILE_DELAYS_SECONDS,
    completion_key,
    completion_represented,
)
from .server_history_transport import (
    HistoricalTripsTransportUnavailable,
    async_fetch_historical_trips,
    historical_transport_available,
    historical_transport_retryable,
    server_history_retry_allowed,
)
from .upstream_compat import (
    freshest_upstream_timestamp,
    get_upstream_coordinator_data,
    resolve_loaded_upstream,
)

_LOGGER = logging.getLogger(__name__)

# Keep the Home Assistant Store major version stable.  The on-disk v1 data
# predates this canonical schema, but `_migrate_data` performs the compatible
# in-data migration.  Bumping Store's major version without its explicit HA
# migration callback makes Home Assistant reject the existing file before our
# safe migration can run.
_STORE_VERSION = 1
_CURVE_STORE_VERSION = 1
_MIN_TRIP_DISTANCE_KM = 1.0
_MAX_TRIP_DISTANCE_KM = 1000.0
_MAX_TRIP_DURATION_SECONDS = 24 * 60 * 60
_MAX_TRIP_SPEED_KMH = 300.0
_MAX_HISTORIC_CAPACITY_AGE = timedelta(days=14)
_MATCH_TOLERANCE = timedelta(minutes=10)


def _number(value: Any) -> float | None:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _parse_time(value: Any) -> datetime | None:
    return dt_util.parse_datetime(str(value)) if value else None


def _duration_seconds(value: Any, start: Any = None, end: Any = None) -> int | None:
    seconds = _number(value)
    if seconds is not None:
        return max(0, round(seconds))
    start_time, end_time = _parse_time(start), _parse_time(end)
    if start_time and end_time:
        return max(0, round((end_time - start_time).total_seconds()))
    return None


def _energy_entry(
    values: Any, energy_type: str = "Electric"
) -> dict[str, Any] | None:
    """Return one typed energy entry without conflating powertrains."""
    if not isinstance(values, list):
        return None
    return next(
        (item for item in values if isinstance(item, dict) and item.get("type") == energy_type),
        None,
    )


def _position(value: Any) -> tuple[float, float] | None:
    if not isinstance(value, dict):
        return None
    geometry = value.get("geometry") if isinstance(value.get("geometry"), dict) else value
    coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        return None
    longitude, latitude = _number(coordinates[0]), _number(coordinates[1])
    if longitude is None or latitude is None:
        return None
    return longitude, latitude


def _position_distance_km(left: Any, right: Any) -> float | None:
    first, second = _position(left), _position(right)
    if not first or not second:
        return None
    # Sufficient for a plausibility decision.  It is deliberately not used for
    # navigation or for changing the backend's raw positions.
    return round(math.hypot((first[0] - second[0]) * 85, (first[1] - second[1]) * 111), 3)


def _trip_soc(trip: dict[str, Any], key: str) -> float | None:
    electric = _energy_entry(trip.get(key))
    return _number(electric.get("level")) if electric else None


def _capacity(value: Any) -> float | None:
    capacity = _number(value)
    return round(capacity, 2) if capacity is not None and capacity > 0 else None


def _charge_type(value: Any, average_power_kw: Any = None) -> str:
    """Normalize only explicitly recorded AC/DC charging-mode evidence."""
    del average_power_kw
    return normalize_charge_type(value)


def _is_real_trip(trip: dict[str, Any]) -> bool:
    distance = _number(trip.get("distance_km", trip.get("distance")))
    return distance is not None and distance > 0


def _trip_quality(
    distance: float | None,
    duration_seconds: int | None,
    start_mileage: float | None,
    end_mileage: float | None,
    average_speed_kmh: float | None,
) -> tuple[bool, list[str]]:
    """Return conservative quality flags for statistics, not raw display.

    A questionable row remains visible in the history, but cannot distort
    rolling consumption.  A source-unit error is repaired for display when a
    plausible distance/duration fallback exists; an impossible fallback is
    marked invalid instead of being rendered as a huge speed.
    """
    flags: list[str] = []
    if distance is None or distance <= 0:
        flags.append("missing_or_non_positive_distance")
    elif distance > _MAX_TRIP_DISTANCE_KM:
        flags.append("distance_outlier")
    if duration_seconds is not None and duration_seconds > _MAX_TRIP_DURATION_SECONDS:
        flags.append("duration_outlier")
    if (
        start_mileage is not None
        and end_mileage is not None
        and distance is not None
        and abs((end_mileage - start_mileage) - distance) > 2.0
    ):
        flags.append("odometer_distance_mismatch")
    if average_speed_kmh is not None and average_speed_kmh > _MAX_TRIP_SPEED_KMH:
        flags.append("speed_outlier")
    return not flags, flags


def _trip_sort_key(trip: dict[str, Any]) -> str:
    return str(trip.get("start_time") or trip.get("startedAt") or trip.get("id") or "")


def _time_in_window(start: Any, end: Any, window_start: Any, window_end: Any) -> bool:
    start_time, end_time = _parse_time(start), _parse_time(end)
    begin, finish = _parse_time(window_start), _parse_time(window_end)
    if not all((start_time, end_time, begin, finish)):
        return False
    return start_time >= begin - _MATCH_TOLERANCE and end_time <= finish + _MATCH_TOLERANCE


def _soc_matches(left: Any, right: Any, tolerance: float = 3.0) -> bool:
    left_number, right_number = _number(left), _number(right)
    return left_number is None or right_number is None or abs(left_number - right_number) <= tolerance


def normalize_trip(
    raw: dict[str, Any], capacity_kwh: Any = None, capacity_source: str | None = None
) -> dict[str, Any]:
    """Normalise one raw Stellantis trip without discarding unknown fields."""
    start, end = raw.get("startedAt"), raw.get("stoppedAt")
    duration = _duration_seconds(raw.get("duration"), start, end)
    distance = _number(raw.get("distance"))
    start_mileage = _number(raw.get("startMileage"))
    end_mileage = start_mileage + distance if start_mileage is not None and distance is not None else None
    start_electric = _energy_entry(raw.get("startEnergies"), "Electric")
    end_electric = _energy_entry(raw.get("endEnergies"), "Electric")
    start_soc = _number(start_electric.get("level")) if start_electric else None
    end_soc = _number(end_electric.get("level")) if end_electric else None
    electric_range_start_km = _number(start_electric.get("autonomy")) if start_electric else None
    electric_range_end_km = _number(end_electric.get("autonomy")) if end_electric else None
    start_fuel = _energy_entry(raw.get("startEnergies"), "Fuel")
    end_fuel = _energy_entry(raw.get("endEnergies"), "Fuel")
    fuel_level_start = _number(start_fuel.get("level")) if start_fuel else None
    fuel_level_end = _number(end_fuel.get("level")) if end_fuel else None
    fuel_range_start_km = _number(start_fuel.get("autonomy")) if start_fuel else None
    fuel_range_end_km = _number(end_fuel.get("autonomy")) if end_fuel else None
    capacity = _capacity(capacity_kwh)

    electric_consumption = _energy_entry(raw.get("energyConsumptions"))
    measured_energy = _number(electric_consumption.get("consumption")) if electric_consumption else None
    # Keep a direct measured zero distinct from absent telemetry. Estimates are
    # applied later by the per-field resolver after local boundary evidence is
    # matched and canonical SOC has been resolved.
    energy_kwh = (
        round(measured_energy / 1000, 3)
        if measured_energy is not None and measured_energy >= 0
        else None
    )
    energy_estimated = False
    energy_source = "stellantis_trip.energy_consumptions" if energy_kwh is not None else "unknown"

    fuel_consumption = _energy_entry(raw.get("energyConsumptions"), "Fuel")
    raw_fuel_consumption = _number(fuel_consumption.get("consumption")) if fuel_consumption else None
    raw_fuel_average = _number(fuel_consumption.get("avgConsumption")) if fuel_consumption else None
    # Upstream Stellantis Vehicles interprets Fuel trip values with /100:
    # consumption -> liters, avgConsumption -> l/100 km. Preserve a real zero.
    fuel_consumption_l = round(raw_fuel_consumption / 100, 3) if raw_fuel_consumption is not None and raw_fuel_consumption >= 0 else None
    fuel_consumption_l_100km = round(raw_fuel_average / 100, 2) if raw_fuel_average is not None and raw_fuel_average >= 0 else None
    if fuel_consumption_l_100km is None and fuel_consumption_l is not None and distance is not None and distance > 0:
        fuel_consumption_l_100km = round(fuel_consumption_l / distance * 100, 2)

    electric_used = bool((energy_kwh is not None and energy_kwh > 0) or (start_soc is not None and end_soc is not None and end_soc < start_soc))
    fuel_used = fuel_consumption_l is not None and fuel_consumption_l > 0
    trip_type = "hybrid" if electric_used and fuel_used else "ice" if fuel_used else "ev" if electric_used else "unknown"

    kinetic = raw.get("kinetic") if isinstance(raw.get("kinetic"), dict) else {}
    raw_avg_speed = _number(kinetic.get("avgSpeed", kinetic.get("averageSpeed")))
    average_speed_kmh, api_speed_kmh, speed_source, speed_flags = resolve_trip_speed(
        raw_avg_speed, distance, duration, max_speed_kmh=_MAX_TRIP_SPEED_KMH
    )
    valid_for_statistics, quality_flags = _trip_quality(
        distance,
        duration,
        start_mileage,
        end_mileage,
        average_speed_kmh,
    )
    quality_flags.extend(speed_flags)
    if "derived_speed_outlier" in speed_flags:
        valid_for_statistics = False
    if start_mileage == 0 and (end_mileage or 0) > 0:
        quality_flags.append("zero_start_odometer_sentinel")
        valid_for_statistics = False

    return {
        "id": raw.get("id"),
        "server_id": raw.get("id"),
        "status": "complete",
        "source": "stellantis_trips",
        "sources": ["stellantis_trips"],
        "confidence": "high" if raw.get("done") is True else "medium",
        "start_time": start,
        "end_time": end,
        "duration_seconds": duration,
        "distance_km": distance,
        "start_mileage_km": start_mileage,
        "end_mileage_km": round(end_mileage, 3) if end_mileage is not None else None,
        # Backwards-compatible aliases for existing cards.
        "start_mileage": start_mileage,
        "end_mileage": round(end_mileage, 3) if end_mileage is not None else None,
        "soc_start": start_soc,
        "soc_end": end_soc,
        "electric_range_start_km": electric_range_start_km,
        "electric_range_end_km": electric_range_end_km,
        "fuel_level_start": fuel_level_start,
        "fuel_level_end": fuel_level_end,
        "fuel_range_start_km": fuel_range_start_km,
        "fuel_range_end_km": fuel_range_end_km,
        "fuel_consumption_l": fuel_consumption_l,
        "fuel_consumption_l_100km": fuel_consumption_l_100km,
        "trip_type": trip_type,
        "capacity_kwh": capacity,
        "energy_kwh": energy_kwh,
        "energy_estimated": energy_estimated,
        "energy_source": energy_source,
        "capacity_source": capacity_source,
        "consumption_kwh_100km": (
            round(energy_kwh / distance * 100, 2)
            if energy_kwh is not None and distance and distance > 0
            else None
        ),
        "energy_per_100_km": (
            round(energy_kwh / distance * 100, 2)
            if energy_kwh is not None and distance and distance > 0
            else None
        ),
        "consumption_estimated": energy_estimated,
        "average_speed_kmh": round(average_speed_kmh, 1) if average_speed_kmh is not None else None,
        "average_speed": round(average_speed_kmh, 1) if average_speed_kmh is not None else None,
        "raw_average_speed_kmh": round(api_speed_kmh, 1) if api_speed_kmh is not None else None,
        "speed_source": speed_source,
        "valid_for_statistics": valid_for_statistics,
        "quality_flags": quality_flags,
        "raw_start_position": raw.get("startPosition"),
        "raw_stop_position": raw.get("stopPosition"),
        "display_start_position": raw.get("startPosition"),
        "display_end_position": raw.get("stopPosition"),
        "position_source": "raw_stop" if _position(raw.get("stopPosition")) else None,
        "created_at": raw.get("createdAt"),
        "updated_at": raw.get("updatedAt"),
        "raw_server": dict(raw),
        "field_sources": {
            "soc_start": "stellantis_trip.startEnergies.Electric.level" if start_soc is not None else "unknown",
            "soc_end": "stellantis_trip.endEnergies.Electric.level" if end_soc is not None else "unknown",
            "electric_range_start_km": "stellantis_trip.startEnergies.Electric.autonomy" if electric_range_start_km is not None else "unknown",
            "electric_range_end_km": "stellantis_trip.endEnergies.Electric.autonomy" if electric_range_end_km is not None else "unknown",
            "fuel_level_start": "stellantis_trip.startEnergies.Fuel.level" if fuel_level_start is not None else "unknown",
            "fuel_level_end": "stellantis_trip.endEnergies.Fuel.level" if fuel_level_end is not None else "unknown",
            "fuel_range_start_km": "stellantis_trip.startEnergies.Fuel.autonomy" if fuel_range_start_km is not None else "unknown",
            "fuel_range_end_km": "stellantis_trip.endEnergies.Fuel.autonomy" if fuel_range_end_km is not None else "unknown",
            "fuel_consumption_l": "stellantis_trip.energyConsumptions.Fuel.consumption" if fuel_consumption_l is not None else "unknown",
            "fuel_consumption_l_100km": (
                "stellantis_trip.energyConsumptions.Fuel.avgConsumption"
                if raw_fuel_average is not None and raw_fuel_average >= 0
                else "derived_from_server_fuel_and_distance"
                if fuel_consumption_l_100km is not None
                else "unknown"
            ),
            "energy_kwh": (
                "stellantis_trip.energyConsumptions.Electric.consumption"
                if energy_kwh is not None
                else "unknown"
            ),
        },
        "field_conflicts": {},
    }


def derive_trip_display_positions(trips: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep raw positions intact and derive a more plausible display target."""
    real_trips = [trip for trip in sorted(trips, key=_trip_sort_key) if _is_real_trip(trip)]
    following_start: dict[str, Any] = {}
    for previous, following in zip(real_trips, real_trips[1:]):
        if previous.get("id"):
            following_start[str(previous["id"])] = following.get("raw_start_position")

    for trip in trips:
        start, stop = trip.get("raw_start_position"), trip.get("raw_stop_position")
        distance = _number(trip.get("distance_km"))
        stop_distance = _position_distance_km(start, stop)
        next_start = following_start.get(str(trip.get("id")))
        if distance and distance > _MIN_TRIP_DISTANCE_KM and stop_distance is not None and stop_distance <= 0.3 and _position(next_start):
            trip["display_end_position"] = next_start
            trip["position_source"] = "next_real_trip_start"
        elif _position(stop):
            trip["display_end_position"] = stop
            trip["position_source"] = "raw_stop"
        else:
            trip["display_end_position"] = None
            trip["position_source"] = None
    return trips


def reconstruct_charge_windows(trips: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Create fallback charge events only from adjacent real server trips."""
    real_trips = [trip for trip in sorted(trips, key=_trip_sort_key) if _is_real_trip(trip)]
    charges: list[dict[str, Any]] = []
    for previous, following in zip(real_trips, real_trips[1:]):
        # A positive SOC delta between two trips is a useful BEV fallback, but
        # it is not proof of external charging on a PHEV/Hybrid. Those vehicles
        # can gain SOC through powertrain operation or regeneration. Real
        # plugged/charging sessions are still retained through observed charge
        # evidence and merged independently below.
        if not allow_soc_only_charge_reconstruction(previous, following):
            continue
        soc_start, soc_end = _number(previous.get("soc_end")), _number(following.get("soc_start"))
        window_start, window_end = previous.get("end_time"), following.get("start_time")
        if (
            soc_start is None
            or soc_end is None
            or soc_end <= soc_start
            or not window_start
            or not window_end
            or not previous.get("id")
            or not following.get("id")
        ):
            continue
        delta_soc = round(soc_end - soc_start, 1)
        capacity = _capacity(following.get("capacity_kwh") or previous.get("capacity_kwh"))
        energy = round(delta_soc * capacity / 100, 3) if capacity is not None else None
        charge_id = f"charge:{previous['id']}:{following['id']}"
        charges.append(
            {
                "id": charge_id,
                "server_id": charge_id,
                "status": "complete",
                "quality": "reconstructed",
                "source": "stellantis_trip_soc",
                "sources": ["stellantis_trips"],
                "previous_trip_id": previous["id"],
                "next_trip_id": following["id"],
                "parking_mileage_km": previous.get("end_mileage_km"),
                "window_start": window_start,
                "window_end": window_end,
                "standstill_duration_seconds": _duration_seconds(None, window_start, window_end),
                "start_time": None,
                "end_time": None,
                "charging_duration_seconds": None,
                "soc_start": soc_start,
                "soc_end": soc_end,
                "delta_soc": delta_soc,
                "capacity_kwh": capacity,
                "energy_kwh": energy,
                "battery_energy_added_kwh": energy,
                "energy_estimated": True,
                "energy_source": "soc_delta_between_real_trips",
                "average_power_kw": None,
                "average_power_estimated": True,
                "maximum_power_kw": None,
                "charge_type": "Unknown",
                "location": following.get("raw_start_position"),
                "location_source": "next_trip_start" if _position(following.get("raw_start_position")) else None,
                "has_charge_curve": False,
                "samples": [],
                "confidence": "medium" if delta_soc > 1 else "low",
                "estimated": True,
            }
        )
    return charges


def normalize_observed_charge(
    local: dict[str, Any], source: str = "ha_live"
) -> dict[str, Any] | None:
    """Map one restart-safe local/Recorder session to the canonical contract."""
    start, end = local.get("start_time"), local.get("end_time")
    if not start or not end:
        return None
    capacity = _capacity(local.get("capacity_kwh"))
    samples = [sample for sample in local.get("samples", []) if isinstance(sample, dict)]
    local_id = str(local.get("id") or start)
    average_power = _number(local.get("average_power_kw"))
    field_sources = {
        key: value
        for key, value in {
            "soc_start": local.get("soc_start_source"),
            "soc_end": local.get("soc_end_source"),
            "charge_type": local.get("charge_type_source"),
            "energy_kwh": local.get("energy_source"),
        }.items()
        if isinstance(value, str) and value
    }
    normalized = {
        "id": f"charge-{start}",
        "raw_live_id": local_id,
        "status": "complete",
        "quality": "observed",
        "source": source,
        "sources": [source],
        "window_start": start,
        "window_end": end,
        "standstill_duration_seconds": _duration_seconds(local.get("duration_seconds"), start, end),
        "start_time": start,
        "end_time": end,
        "charging_duration_seconds": _duration_seconds(local.get("duration_seconds"), start, end),
        "soc_start": _number(local.get("soc_start")),
        "soc_end": _number(local.get("soc_end")),
        "capacity_kwh": capacity,
        "start_mileage_km": _number(local.get("start_mileage")),
        "energy_kwh": _number(local.get("energy_kwh")),
        "battery_energy_added_kwh": _number(local.get("energy_kwh")),
        "energy_estimated": bool(local.get("estimated", True)),
        "energy_source": local.get("energy_source"),
        "average_power_kw": average_power,
        "average_power_estimated": bool(local.get("power_estimated", True)),
        "maximum_power_kw": _number(local.get("maximum_power_kw")),
        "charge_type": normalize_charge_type(local.get("charge_type")),
        "location": local.get("location"),
        "location_source": local.get("location_source"),
        "previous_trip_id": None,
        "next_trip_id": None,
        "has_charge_curve": len(samples) >= 2,
        "samples": samples,
        "sample_count": int(_number(local.get("sample_count")) or len(samples)),
        "source_timestamp_count": int(_number(local.get("source_timestamp_count")) or 0),
        "ha_fallback_timestamp_count": int(_number(local.get("ha_fallback_timestamp_count")) or 0),
        "minimum_power_kw": _number(local.get("minimum_power_kw")),
        "median_power_kw": _number(local.get("median_power_kw")),
        "maximum_power_kw_estimated": bool(local.get("maximum_power_kw_estimated", True)),
        "power_estimated": bool(local.get("power_estimated", True)),
        "power_source": local.get("power_source"),
        "field_sources": field_sources,
        "quality_flags": list(local.get("quality_flags") or []),
        "confidence": "high",
        "estimated": bool(local.get("estimated", True)),
    }
    return merge_charge_evidence(normalized, {})


def merge_charges(
    charge_windows: list[dict[str, Any]], observed_charges: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Merge observed sessions into server windows, including split charging.

    A server parking window can contain multiple real charging sessions.  A
    single observed session must not be required to explain the complete
    window SOC delta; the observed sessions together may cover it.
    """
    merged: list[dict[str, Any]] = []
    claimed_observed: set[int] = set()
    suppressed_windows: set[int] = set()

    def match_score(observed: dict[str, Any], window: dict[str, Any]) -> tuple[float, float, float]:
        observed_start, observed_end = _parse_time(observed.get("start_time")), _parse_time(observed.get("end_time"))
        window_start, window_end = _parse_time(window.get("window_start")), _parse_time(window.get("window_end"))
        overlap = 0.0
        if observed_start and observed_end and window_start and window_end:
            overlap = max(0.0, (min(observed_end, window_end) - max(observed_start, window_start)).total_seconds())
        observed_duration = max(1.0, (observed_end - observed_start).total_seconds()) if observed_start and observed_end else 1.0
        overlap_penalty = 1 - min(1.0, overlap / observed_duration)
        mileage = _number(observed.get("start_mileage_km"))
        parking_mileage = _number(window.get("parking_mileage_km"))
        mileage_penalty = abs(mileage - parking_mileage) if mileage is not None and parking_mileage is not None else 0.5
        location_distance = _position_distance_km(observed.get("location"), window.get("location"))
        location_penalty = location_distance if location_distance is not None else 0.5
        return overlap_penalty, mileage_penalty, location_penalty

    def enrich(observed: dict[str, Any], window: dict[str, Any], *, split: dict[str, Any] | None = None) -> dict[str, Any]:
        score = match_score(observed, window)
        enriched = dict(window)
        enriched.update(observed)
        enriched.update(
            {
                "window_start": window["window_start"],
                "window_end": window["window_end"],
                "standstill_duration_seconds": window.get("standstill_duration_seconds"),
                "previous_trip_id": window.get("previous_trip_id"),
                "next_trip_id": window.get("next_trip_id"),
                "location": window.get("location"),
                "location_source": window.get("location_source"),
                "observed_location": observed.get("observed_location") or observed.get("location"),
                "observed_location_source": observed.get("observed_location_source") or observed.get("location_source"),
                "parking_location": window.get("location"),
                "parking_location_source": window.get("location_source"),
                "match_metadata": {
                    "time_overlap_ratio": round(1 - score[0], 3),
                    "start_mileage_delta_km": (
                        round(abs(_number(observed.get("start_mileage_km")) - _number(window.get("parking_mileage_km"))), 3)
                        if _number(observed.get("start_mileage_km")) is not None and _number(window.get("parking_mileage_km")) is not None
                        else None
                    ),
                    "location_distance_km": _position_distance_km(observed.get("location"), window.get("location")),
                    **({"split_session_coverage": split} if split else {}),
                },
                "sources": list(dict.fromkeys([
                    *(observed.get("sources") or [observed.get("source")]),
                    "stellantis_trips",
                ])),
                "quality": "observed",
                "source": observed.get("source") or "ha_live",
                "confidence": "high",
            }
        )
        return enriched

    def positive_delta(observed: dict[str, Any]) -> float | None:
        start, end = _number(observed.get("soc_start")), _number(observed.get("soc_end"))
        return round(end - start, 1) if start is not None and end is not None and end > start else None

    # First resolve split observed sessions as a group.  This suppresses only
    # the reconstructed fallback; the observed sessions remain separate rows.
    for window in charge_windows:
        candidates = [
            (index, observed)
            for index, observed in enumerate(observed_charges)
            if index not in claimed_observed
            and _time_in_window(
                observed.get("start_time"), observed.get("end_time"),
                window.get("window_start"), window.get("window_end"),
            )
        ]
        positive = [(index, observed, positive_delta(observed)) for index, observed in candidates]
        positive = [(index, observed, delta) for index, observed, delta in positive if delta is not None]
        window_start_soc = _number(window.get("soc_start"))
        window_end_soc = _number(window.get("soc_end"))
        target_delta = (
            round(window_end_soc - window_start_soc, 1)
            if window_start_soc is not None and window_end_soc is not None and window_end_soc > window_start_soc
            else None
        )
        if len(positive) < 2 or target_delta is None:
            continue
        covered_start = min(_number(observed.get("soc_start")) for _, observed, _ in positive)
        covered_end = max(_number(observed.get("soc_end")) for _, observed, _ in positive)
        total_delta = round(sum(delta for _, _, delta in positive), 1)
        tolerance = max(2.0, min(4.0, float(len(positive))))
        if (
            covered_start is None
            or covered_end is None
            or covered_start > window_start_soc + tolerance
            or covered_end < window_end_soc - tolerance
            or abs(total_delta - target_delta) > tolerance
        ):
            continue
        coverage = {
            "observed_session_count": len(positive),
            "window_soc_delta": target_delta,
            "covered_soc_start": covered_start,
            "covered_soc_end": covered_end,
            "observed_soc_delta_sum": total_delta,
            "soc_tolerance": tolerance,
        }
        suppressed_windows.add(id(window))
        for index, observed, _ in positive:
            claimed_observed.add(index)
            merged.append(enrich(observed, window, split=coverage))

    remaining_windows = [window for window in charge_windows if id(window) not in suppressed_windows]
    for index, observed in enumerate(observed_charges):
        if index in claimed_observed:
            continue
        time_matches = [
            window
            for window in remaining_windows
            if _time_in_window(
                observed.get("start_time"),
                observed.get("end_time"),
                window.get("window_start"),
                window.get("window_end"),
            )
        ]
        if len(time_matches) == 1:
            matches = time_matches
        else:
            matches = [
                window
                for window in time_matches
                if _soc_matches(observed.get("soc_start"), window.get("soc_start"))
                and _soc_matches(observed.get("soc_end"), window.get("soc_end"))
            ]
        if matches:
            matched = min(matches, key=lambda window: match_score(observed, window))
            remaining_windows.remove(matched)
            merged.append(enrich(observed, matched))
        else:
            merged.append(observed)
    merged.extend(remaining_windows)
    return sorted(
        merged,
        key=lambda charge: str(
            charge.get("start_time") or charge.get("window_start") or charge.get("id") or ""
        ),
    )


class ServerHistoryManager:
    """Maintain raw server data and the single canonical dashboard history."""

    def __init__(self, hass, entry, entity_mapping, metrics=None):
        self.hass = hass
        self.entry = entry
        self.entity_mapping = entity_mapping
        self.metrics = metrics
        slug = entry.data[CONF_VEHICLE_SLUG]
        self._store = Store(hass, _STORE_VERSION, f"{DOMAIN}_{slug}_server_history")
        self._trip_archive_store = Store(hass, 1, f"{DOMAIN}_{slug}_trip_archive")
        self._trip_archive = None
        self._operator_trip_recoveries: list[dict[str, Any]] = []
        self._curve_store = Store(hass, _CURVE_STORE_VERSION, f"{DOMAIN}_{slug}_charge_curves")
        self._curve_data: dict[str, Any] = self._empty_curve_data()
        self.data: dict[str, Any] = self._empty_data()
        self._entities: list[Any] = []
        self._client = None
        self._vehicle = None
        self._latest_recorder_capacity_samples: list[dict[str, Any]] = []
        self._initialize_lock = asyncio.Lock()
        self._reacquire_task: asyncio.Task | None = None
        self._auto_reconcile_task: asyncio.Task | None = None
        self._pending_auto_reconcile: dict[str, dict[str, Any]] = {}
        self._event_unsubs = [
            self.hass.bus.async_listen(
                f"{DOMAIN}_trip_completed", self._handle_trip_completed
            ),
            self.hass.bus.async_listen(
                f"{DOMAIN}_charge_completed", self._handle_charge_completed
            ),
        ]
        self._shutdown_requested = False

    @staticmethod
    def _empty_data() -> dict[str, Any]:
        return {
            "server_trips_raw": [],
            "recorder_observed_charges": [],
            "recorder_observed_charges_archive": [],
            "recorder_capacity_samples": [],
            "recorder_capacity_samples_archive": [],
            "legacy_live_snapshot": None,
            "canonical_trips": [],
            "canonical_charges": [],
            # Kept for entities/cards from versions before the canonical store.
            "trips": [],
            "charges": [],
            "vehicle_info": {},
            "migration_metadata": {"schema": 3, "migrated_at": None},
            "sync_metadata": {"last_sync": None, "sync_mode": None},
            "updated_at": None,
            "last_sync": None,
            "sync_mode": None,
            "error": None,
            "server_history_ready": False,
            "server_history_capability": "unresolved",
            "server_history_reason": "not_initialized",
            "server_history_source": "local_fallback",
            "server_history_error": None,
            "server_history_retryable": False,
            "telemetry": {"available": False},
        }

    @staticmethod
    def _empty_curve_data() -> dict[str, Any]:
        """Return the durable, per-vehicle raw charge-curve store."""
        return {
            "schema": 1,
            "sessions": {},
            "updated_at": None,
        }

    def register_entity(self, entity) -> None:
        self._entities.append(entity)

    @staticmethod
    def _archive_session_key(session: dict[str, Any]) -> str:
        """Build a stable key for one observed charge session."""
        start = session.get("start_time")
        if start:
            return f"start:{start}"
        return f"id:{session.get('id') or ''}"

    @staticmethod
    def _merge_session_samples(
        existing: list[dict[str, Any]], incoming: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Merge raw samples without collapsing changed frozen-source observations."""
        return merge_charge_samples(existing, incoming)


    @classmethod
    def _merge_observed_archive(
        cls, existing: list[dict[str, Any]], incoming: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Append Recorder sessions permanently while allowing later enrichment."""
        merged: dict[str, dict[str, Any]] = {}
        existing_items = existing if isinstance(existing, list) else []
        incoming_items = incoming if isinstance(incoming, list) else []
        for session in [*existing_items, *incoming_items]:
            if not isinstance(session, dict):
                continue
            key = cls._archive_session_key(session)
            previous_key = key if key in merged else next(
                (
                    candidate_key
                    for candidate_key, candidate in merged.items()
                    if same_physical_charge(candidate, session)
                ),
                None,
            )
            previous = merged.get(previous_key) if previous_key else None
            if previous:
                preferred, supplementary = (
                    (session, previous)
                    if session.get("source") == "ha_live"
                    else (previous, session)
                )
                combined = merge_charge_evidence(preferred, supplementary)
                if previous_key != key:
                    merged.pop(previous_key, None)
            else:
                combined = dict(session)
                combined["samples"] = cls._merge_session_samples(
                    [], session.get("samples", [])
                )
            merged[cls._archive_session_key(combined)] = combined
        return sorted(
            merged.values(),
            key=lambda session: str(session.get("start_time") or session.get("id") or ""),
        )

    @staticmethod
    def _merge_capacity_archive(
        existing: list[dict[str, Any]], incoming: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Keep the latest known capacity sample for each source timestamp."""
        merged: dict[str, dict[str, Any]] = {}
        existing_items = existing if isinstance(existing, list) else []
        incoming_items = incoming if isinstance(incoming, list) else []
        for sample in [*existing_items, *incoming_items]:
            if not isinstance(sample, dict) or not sample.get("time"):
                continue
            merged[str(sample["time"])] = sample
        return [merged[key] for key in sorted(merged)]

    @classmethod
    def _curve_sessions_keyed(
        cls, sessions: list[dict[str, Any]]
    ) -> dict[str, dict[str, Any]]:
        """Index full observed sessions by their deterministic start key."""
        return {
            cls._archive_session_key(session): session
            for session in sessions
            if isinstance(session, dict) and cls._archive_session_key(session)
        }

    def _hydrate_observed_sessions(
        self, sessions: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Join metadata from server history with raw samples from curve Store."""
        curve_sessions = self._curve_data.get("sessions", {})
        hydrated: list[dict[str, Any]] = []
        for session in sessions if isinstance(sessions, list) else []:
            if not isinstance(session, dict):
                continue
            curve = curve_sessions.get(self._archive_session_key(session), {})
            combined = merge_charge_evidence(
                session,
                curve if isinstance(curve, dict) else {},
            )
            if combined["samples"]:
                combined["sample_count"] = len(combined["samples"])
                combined["has_charge_curve"] = True
            hydrated.append(combined)
        return self._merge_observed_archive([], hydrated)

    async def _load_curve_store(self) -> None:
        """Load and migrate the separate raw-sample store without data loss."""
        stored = await self._curve_store.async_load()
        if isinstance(stored, dict) and isinstance(stored.get("sessions"), dict):
            self._curve_data = {
                "schema": 1,
                "sessions": self._curve_sessions_keyed(
                    [
                        item
                        for item in stored["sessions"].values()
                        if isinstance(item, dict)
                    ]
                ),
                "updated_at": stored.get("updated_at"),
            }
        else:
            self._curve_data = self._empty_curve_data()

        # Older releases kept complete samples in server_history.  Copy them
        # once into the dedicated Store before the main payload is compacted.
        legacy_sources = [
            *self.data.get("recorder_observed_charges_archive", []),
            *self.data.get("recorder_observed_charges", []),
            *(
                item
                for item in self.data.get("canonical_charges", [])
                if isinstance(item, dict) and item.get("quality") == "observed"
            ),
        ]
        merged = self._merge_observed_archive(
            list(self._curve_data.get("sessions", {}).values()), legacy_sources
        )
        new_sessions = self._curve_sessions_keyed(merged)
        if new_sessions != self._curve_data.get("sessions", {}):
            self._curve_data["sessions"] = new_sessions
            self._curve_data["updated_at"] = dt_util.utcnow().isoformat()
            await self._curve_store.async_save(self._curve_data)
        self.data["recorder_observed_charges_archive"] = self._hydrate_observed_sessions(
            self.data.get("recorder_observed_charges_archive", [])
        )
        self._update_archive_metadata()

    async def _sync_curve_store(self, sessions: list[dict[str, Any]]) -> None:
        """Merge current Recorder/live sessions and persist all raw samples."""
        merged = self._merge_observed_archive(
            list(self._curve_data.get("sessions", {}).values()), sessions
        )
        new_sessions = self._curve_sessions_keyed(merged)
        if new_sessions == self._curve_data.get("sessions", {}):
            self.data["recorder_observed_charges_archive"] = self._hydrate_observed_sessions(
                sessions
            )
            self._update_archive_metadata()
            return
        self._curve_data["sessions"] = new_sessions
        self._curve_data["updated_at"] = dt_util.utcnow().isoformat()
        await self._curve_store.async_save(self._curve_data)
        self.data["recorder_observed_charges_archive"] = self._hydrate_observed_sessions(
            sessions
        )
        self._update_archive_metadata()

    @staticmethod
    def _without_samples(value: Any) -> Any:
        """Keep main history compact; raw samples live in charge_curves Store."""
        if not isinstance(value, dict):
            return value
        compact = dict(value)
        compact.pop("samples", None)
        return compact

    def _persistable_data(self) -> dict[str, Any]:
        """Return server history metadata without duplicating curve payloads."""
        payload = dict(self.data)
        for key in (
            "recorder_observed_charges",
            "recorder_observed_charges_archive",
            "canonical_charges",
            "charges",
        ):
            if isinstance(payload.get(key), list):
                payload[key] = [self._without_samples(item) for item in payload[key]]
        return payload

    def _update_archive_metadata(self) -> None:
        archive = self.data.get("recorder_observed_charges_archive", [])
        self.data["archive_metadata"] = {
            "observed_charge_count": len(archive),
            "oldest_observed_charge": archive[0].get("start_time") if archive else None,
            "newest_observed_charge": archive[-1].get("start_time") if archive else None,
            "capacity_sample_count": len(self.data.get("recorder_capacity_samples_archive", [])),
            "curve_store": True,
            "raw_sample_session_count": len(self._curve_data.get("sessions", {})),
            "raw_sample_count": sum(
                len(session.get("samples", []))
                for session in self._curve_data.get("sessions", {}).values()
                if isinstance(session, dict)
            ),
            "curve_oldest_session": next(
                iter(self._curve_data.get("sessions", {}).values()), {}
            ).get("start_time") if self._curve_data.get("sessions") else None,
            "updated_at": dt_util.utcnow().isoformat(),
        }

    def _migrate_data(self, stored: dict[str, Any]) -> None:
        """Read v1 data without losing its raw fields, then rebuild v2 aliases."""
        if isinstance(stored.get("server_trips_raw"), list):
            self.data.update(stored)
            self.data.setdefault("server_history_retryable", False)
            self.data.setdefault("recorder_observed_charges_archive", [])
            self.data.setdefault("recorder_capacity_samples_archive", [])
            self.data["recorder_observed_charges_archive"] = self._merge_observed_archive(
                self.data["recorder_observed_charges_archive"],
                self.data.get("recorder_observed_charges", []),
            )
            self.data["recorder_capacity_samples_archive"] = self._merge_capacity_archive(
                self.data["recorder_capacity_samples_archive"],
                self.data.get("recorder_capacity_samples", []),
            )
            self.data["migration_metadata"] = {
                **self.data.get("migration_metadata", {}),
                "schema": 3,
                "observed_charge_archive": True,
            }
            self._update_archive_metadata()
            return
        legacy_trips = [item for item in stored.get("trips", []) if isinstance(item, dict)]
        raw_trips = [
            item.get("raw_server") if isinstance(item.get("raw_server"), dict) else {
                key: value
                for key, value in item.items()
                if key
                not in {
                    "server_id", "source", "sources", "estimated", "confidence", "start_time",
                    "end_time", "duration_seconds", "distance_km", "start_mileage", "end_mileage",
                    "soc_start", "soc_end", "capacity_kwh", "energy_kwh", "energy_source",
                    "energy_estimated", "energy_per_100_km", "average_speed", "avg_consumption_raw",
                }
            }
            for item in legacy_trips
        ]
        self.data.update(self._empty_data())
        self.data["server_trips_raw"] = [item for item in raw_trips if item.get("id")]
        self.data["vehicle_info"] = stored.get("vehicle_info", {})
        self.data["telemetry"] = stored.get("telemetry", {"available": False})
        self.data["recorder_observed_charges_archive"] = self._merge_observed_archive(
            stored.get("recorder_observed_charges", []),
            [
                item for item in stored.get("canonical_charges", [])
                if isinstance(item, dict) and item.get("quality") == "observed"
            ],
        )
        self.data["recorder_capacity_samples_archive"] = self._merge_capacity_archive(
            stored.get("recorder_capacity_samples", []), []
        )
        self.data["migration_metadata"] = {
            "schema": 3,
            "migrated_at": dt_util.utcnow().isoformat(),
            "from_schema": 1,
            "observed_charge_archive": True,
        }
        self._update_archive_metadata()

    def _capacity_for_trip(self, raw: dict[str, Any]) -> tuple[float | None, str | None]:
        historic, sample_time = self._historical_capacity_sample(raw.get("startedAt"))
        if historic is not None and sample_time is not None:
            event_time = _parse_time(raw.get("startedAt"))
            source = (
                "recorder_capacity_sample"
                if event_time is not None and event_time - _MAX_HISTORIC_CAPACITY_AGE <= sample_time
                else "recorder_capacity_sample_stale"
            )
            return historic, source
        # A matching local live trip may have captured the event capacity.
        raw_start = _parse_time(raw.get("startedAt"))
        raw_end = _parse_time(raw.get("stoppedAt"))
        raw_mileage = _number(raw.get("startMileage"))
        raw_distance = _number(raw.get("distance"))
        for trip in getattr(self.metrics, "data", {}).get("trips", []) if self.metrics else []:
            if not isinstance(trip, dict):
                continue
            usable, _flags = local_trip_backfill_quality(trip)
            local_start = _parse_time(trip.get("start_time"))
            local_end = _parse_time(trip.get("end_time"))
            local_mileage = _number(trip.get("start_mileage"))
            local_distance = _number(trip.get("distance_km"))
            if not usable or not all((raw_start, raw_end, local_start, local_end)):
                continue
            if (
                abs((raw_start - local_start).total_seconds()) <= 5 * 60
                and abs((raw_end - local_end).total_seconds()) <= 5 * 60
                and raw_mileage is not None
                and local_mileage is not None
                and abs(raw_mileage - local_mileage) <= 0.5
                and raw_distance is not None
                and local_distance is not None
                and abs(raw_distance - local_distance) <= max(0.5, raw_distance * 0.15)
                and _number(trip.get("capacity_kwh")) is not None
            ):
                return _capacity(trip.get("capacity_kwh")), "sv_local_trip_boundary"
        capacity_entity = self.entity_mapping.get("battery_capacity")
        current = self.hass.states.get(capacity_entity) if capacity_entity else None
        if current and _number(current.state) is not None:
            return _capacity(current.state), "upstream_capacity_entity"
        if self.metrics:
            resolved, source = self.metrics.battery_capacity()
            return _capacity(resolved), source
        return None, None

    def _historical_capacity(self, timestamp: Any) -> float | None:
        capacity, _sample_time = self._historical_capacity_sample(timestamp)
        return capacity

    def _historical_capacity_sample(self, timestamp: Any) -> tuple[float | None, datetime | None]:
        event_time = _parse_time(timestamp)
        if event_time is None:
            return None, None
        candidates = []
        for sample in self.data.get("recorder_capacity_samples_archive", self.data.get("recorder_capacity_samples", [])):
            if not isinstance(sample, dict):
                continue
            sample_time = _parse_time(sample.get("time"))
            capacity = _number(sample.get("capacity_kwh"))
            if sample_time and capacity is not None and capacity > 0 and sample_time <= event_time:
                candidates.append((sample_time, capacity))
        if not candidates:
            return None, None
        sample_time, capacity = max(candidates, key=lambda item: item[0])
        return _capacity(capacity), sample_time

    def _rebuild_canonical(self) -> None:
        self.data["recorder_observed_charges_archive"] = self._hydrate_observed_sessions(
            self.data.get("recorder_observed_charges_archive", [])
        )
        trips = [
            normalize_trip(raw, *self._capacity_for_trip(raw))
            for raw in self.data.get("server_trips_raw", [])
            if isinstance(raw, dict) and raw.get("id")
        ]
        local_trips = [
            item
            for item in getattr(self.metrics, "data", {}).get("trips", [])
            if isinstance(item, dict)
        ] if self.metrics else []
        trips, quarantined = partition_replayed_trips(trips)
        self.data["quarantined_trip_replays"] = quarantined
        trips = repair_trip_odometer_continuity(trips, local_trips)
        trips = resolve_canonical_trip_fields(trips, local_trips)
        by_id = {trip["id"]: trip for trip in trips if trip.get("id")}
        all_trips = derive_trip_display_positions(
            sorted(by_id.values(), key=_trip_sort_key)
        )
        self._annotate_legacy_trip_matches(all_trips)
        observed_by_id: dict[str, dict[str, Any]] = {}

        def add_observed(normalized: dict[str, Any], *, prefer_new: bool) -> None:
            """Keep one canonical row for each strongly matched physical charge.

            Physical interval identity is resolved independently from SOC/type/
            energy because those telemetry fields can conflict across local,
            Recorder and later REST evidence.
            """
            existing_key = next(
                (
                    key
                    for key, existing in observed_by_id.items()
                    if key == normalized["id"]
                    or same_physical_charge(existing, normalized)
                ),
                None,
            )
            if existing_key is None:
                observed_by_id[normalized["id"]] = normalized
                return

            existing = observed_by_id.pop(existing_key)
            preferred, supplementary = (
                (normalized, existing) if prefer_new else (existing, normalized)
            )
            merged = merge_charge_evidence(preferred, supplementary)
            merged["id"] = preferred.get("id") or supplementary.get("id")
            observed_by_id[merged["id"]] = merged

        for recorder_charge in self.data.get(
            "recorder_observed_charges_archive",
            self.data.get("recorder_observed_charges", []),
        ):
            if normalized := normalize_observed_charge(recorder_charge, "ha_recorder"):
                add_observed(normalized, prefer_new=False)
        # Persisted live results are preferred over a Recorder reconstruction
        # at the same start time because their on/off boundaries are captured
        # directly by the integration.
        for local_charge in getattr(self.metrics, "data", {}).get("charges", []) if self.metrics else []:
            if isinstance(local_charge, dict) and (normalized := normalize_observed_charge(local_charge)):
                add_observed(normalized, prefer_new=True)
        windows = reconstruct_charge_windows(all_trips)
        canonical_charges = merge_charges(windows, list(observed_by_id.values()))
        # Preserve the selected original observations even after the bounded
        # metrics working set rolls over. They are gap candidates only, not
        # extra server rows or unrestricted energy backfill. Live valid rows
        # take precedence for the same ID; the existing gap resolver rejects
        # ambiguous candidates and overlaps with real server journeys.
        local_ids = {row.get("id") for row in local_trips}
        recovery_inputs = local_trips + [
            row for row in getattr(self, "_operator_trip_recoveries", [])
            if row["id"] not in local_ids
        ]
        recovered = recover_local_odometer_gaps(all_trips, recovery_inputs)
        self.data["canonical_trips"] = all_trips
        self.data["canonical_charges"] = canonical_charges
        self.data["recovered_local_trips"] = recovered
        self.data["trips"] = sorted(
            [trip for trip in [*all_trips, *recovered] if _is_real_trip(trip)],
            key=_trip_sort_key,
        )
        self.data["charges"] = canonical_charges
        self.data["confirmed_plug_windows"] = plug_windows_without_driving(
            self.data.get("plug_connection_windows", []), self.data["trips"]
        )
        self._update_archive_metadata()

    def _annotate_legacy_trip_matches(self, server_trips: list[dict[str, Any]]) -> None:
        """Attach comparison metadata without making local rows canonical."""
        legacy = self.data.get("legacy_live_snapshot") or {}
        local_trips = [row for row in legacy.get("trips", []) if isinstance(row, dict)]
        for server_trip in server_trips:
            if not _is_real_trip(server_trip):
                continue
            start_time = _parse_time(server_trip.get("start_time"))
            start_mileage = _number(server_trip.get("start_mileage"))
            distance = _number(server_trip.get("distance_km"))
            candidates: list[tuple[float, dict[str, Any]]] = []
            for local_trip in local_trips:
                local_start = _parse_time(local_trip.get("start_time"))
                local_mileage = _number(local_trip.get("start_mileage"))
                local_distance = _number(local_trip.get("distance_km"))
                mileage_delta = abs(start_mileage - local_mileage) if start_mileage is not None and local_mileage is not None else None
                time_delta = abs((start_time - local_start).total_seconds()) if start_time and local_start else None
                distance_delta = abs(distance - local_distance) if distance is not None and local_distance is not None else None
                if not ((mileage_delta is not None and mileage_delta <= 0.2) or (time_delta is not None and time_delta <= 15 * 60)):
                    continue
                if distance_delta is not None and distance_delta > 2:
                    continue
                candidates.append(((mileage_delta or 1) * 100 + (time_delta or 15 * 60) / 60, local_trip))
            if not candidates:
                continue
            _, matched = min(candidates, key=lambda item: item[0])
            server_trip["legacy_live_match"] = {
                "local_id": matched.get("id"),
                "distance_delta_km": round((distance or 0) - (_number(matched.get("distance_km")) or 0), 3),
                "soc_start_delta": (
                    round(((_number(server_trip.get("soc_start")) or 0) - (_number(matched.get("soc_start")) or 0)), 1)
                    if _number(server_trip.get("soc_start")) is not None and _number(matched.get("soc_start")) is not None
                    else None
                ),
                "soc_end_delta": (
                    round(((_number(server_trip.get("soc_end")) or 0) - (_number(matched.get("soc_end")) or 0)), 1)
                    if _number(server_trip.get("soc_end")) is not None and _number(matched.get("soc_end")) is not None
                    else None
                ),
            }

    def _history_transport_available(self) -> bool:
        """Return whether the loaded upstream auth transport is available."""
        return historical_transport_available(self._client)

    def server_history_status(self) -> dict[str, Any]:
        """Return the one canonical server-capability/readiness decision."""
        supported = self._history_transport_available()
        ready = bool(supported and self.data.get("server_history_ready"))
        return {
            "server_history_ready": ready,
            "server_history_capability": (
                "authenticated_trips_transport"
                if supported
                else self.data.get("server_history_capability", "unsupported")
            ),
            "server_history_reason": self.data.get("server_history_reason", "not_initialized"),
            "server_history_source": "server" if ready else "local_fallback",
        }

    def _mark_server_history_unavailable(
        self,
        reason: str,
        *,
        capability: str | None = None,
        retryable: bool = False,
    ) -> None:
        """Keep archived rows while making the current server source unavailable."""
        self.data["server_history_ready"] = False
        self.data["server_history_capability"] = capability or (
            "authenticated_trips_transport"
            if self._history_transport_available()
            else "unsupported"
        )
        self.data["server_history_reason"] = reason
        self.data["server_history_source"] = "local_fallback"
        self.data["server_history_retryable"] = retryable

    def _mark_server_history_ready(self) -> None:
        self.data["server_history_ready"] = True
        self.data["server_history_capability"] = "authenticated_trips_transport"
        self.data["server_history_reason"] = "sync_succeeded"
        self.data["server_history_source"] = "server"
        self.data["server_history_error"] = None
        self.data["server_history_retryable"] = False

    async def async_full_sync(self) -> None:
        """Refresh all server pages without deleting rows before success."""
        if not self._history_transport_available():
            self._mark_server_history_unavailable(
                "unsupported_upstream_capability",
                capability="unsupported",
            )
            await self._store.async_save(self._persistable_data())
            for entity in self._entities:
                entity.async_write_ha_state()
            return
        await self.async_initialize(_force_full=True)

    async def async_initialize(self, _retry: int = 0, _force_full: bool = False) -> None:
        """Initialize once and keep unresolved upstream lookup alive."""
        async with self._initialize_lock:
            await self._async_initialize_once(_force_full=_force_full)
        if (
            not _force_full
            and not self._shutdown_requested
            and server_history_retry_allowed(
                self.data.get("server_history_reason"),
                bool(self.data.get("server_history_retryable")),
            )
        ):
            self._schedule_reacquisition()

    async def _async_load_operator_trip_recoveries(self) -> bool:
        """Restore explicitly selected local evidence before canonical rebuilds."""
        evidence = getattr(self.metrics, "evidence_archive", None)
        if evidence is None:
            self.data["operator_trip_recovery_status"] = "not_available"
            return False
        try:
            rows = await self.hass.async_add_executor_job(read_trip_recoveries, evidence.path)
        except (OSError, ValueError, sqlite3.Error):
            # Keep the last successfully read in-memory evidence on transient
            # failure; never clear the immutable journal or claim a fresh read.
            self.data["operator_trip_recovery_status"] = "read_failed"
            _LOGGER.warning("Could not read operator trip recovery evidence")
            return False
        self._operator_trip_recoveries = rows
        self.data["operator_trip_recovery_status"] = "ok"
        self.data["operator_trip_recovery_count"] = len(rows)
        return True

    async def _async_initialize_once(self, _force_full: bool = False) -> None:
        stored = await self._store.async_load()
        if isinstance(stored, dict):
            self._migrate_data(stored)
        prior_operator_count = self.data.get("operator_trip_recovery_count", 0)
        recovery_loaded = await self._async_load_operator_trip_recoveries()
        # A stored timestamp/row set is archival until this process proves a
        # current callable capability and completes a successful sync.
        self.data["server_history_ready"] = False
        self.data["server_history_source"] = "local_fallback"
        self.data["server_history_reason"] = "initializing"
        await self._load_curve_store()
        archived = await self._trip_archive_store.async_load()
        if archived is None:
            archived = empty_trip_archive()
        current = self.data.get("server_trips_raw", [])
        merged = merge_trip_versions(archived, current, prefer_incoming=archived.get("recovery_pending") is True)
        if archived != merged:
            await self._trip_archive_store.async_save(merged)
        self._trip_archive = merged
        restored = sorted(archive_rows(merged), key=_trip_sort_key)
        # Re-evaluate selected local evidence even if the raw server archive
        # did not change. This also covers a restart while upstream is offline.
        if restored != current or (
            recovery_loaded and restored
            and (self._operator_trip_recoveries or prior_operator_count)
        ):
            self.data["server_trips_raw"] = restored
            self._rebuild_canonical()
        if self.data.get("legacy_live_snapshot") is None and self.metrics:
            # Preserve the pre-migration local results in the new store as a
            # restore/comparison artifact. The original metrics Store remains
            # untouched and is still the authoritative rollback source.
            self.data["legacy_live_snapshot"] = {
                "captured_at": dt_util.utcnow().isoformat(),
                "trips": [item for item in self.metrics.data.get("trips", []) if isinstance(item, dict)],
                "charges": [item for item in self.metrics.data.get("charges", []) if isinstance(item, dict)],
                "last_trip": self.metrics.data.get("last_trip"),
                "last_charge": self.metrics.data.get("last_charge"),
            }
            self.data["migration_metadata"] = {
                **self.data.get("migration_metadata", {}),
                "legacy_snapshot_captured_at": self.data["legacy_live_snapshot"]["captured_at"],
                "legacy_trip_count": len(self.data["legacy_live_snapshot"]["trips"]),
                "legacy_charge_count": len(self.data["legacy_live_snapshot"]["charges"]),
            }
        self._client, self._vehicle = self._resolve_upstream()
        if not self._client or not self._vehicle:
            self._mark_server_history_unavailable(
                "upstream_vehicle_unavailable",
                capability="unresolved",
                retryable=True,
            )
            self.data["error"] = "upstream_vehicle_unavailable"
            await self._async_range_fallback()
            await self._store.async_save(self._persistable_data())
            for entity in self._entities:
                entity.async_write_ha_state()
            return

        self.data["vehicle_info"] = self._public_vehicle_info(self._vehicle)
        maintenance_reader = getattr(self._client, "get_vehicle_maintenance", None)
        if maintenance_reader is not None:
            try:
                maintenance = await maintenance_reader(self._vehicle)
            except Exception as err:  # Maintenance is optional and must not break history.
                _LOGGER.debug("Could not read Stellantis maintenance data: %s", err)
                maintenance = {}
            self.data["vehicle_info"]["maintenance"] = self._public_maintenance_info(maintenance)

        if not self._history_transport_available():
            self._mark_server_history_unavailable(
                "unsupported_upstream_capability",
                capability="unsupported",
            )
            self.data["error"] = "server_history_unsupported"
            await self._async_range_fallback()
            await self._store.async_save(self._persistable_data())
            for entity in self._entities:
                entity.async_write_ha_state()
            return

        # Do not expose stale server rows as ready while a new sync is running.
        self._mark_server_history_unavailable(
            "sync_pending", capability="authenticated_trips_transport"
        )
        self._latest_recorder_capacity_samples = list(self.data.get("recorder_capacity_samples", []))
        self.data["recorder_observed_charges"] = await self._async_recorder_charges()
        self.data["recorder_observed_charges_archive"] = self._merge_observed_archive(
            self.data.get("recorder_observed_charges_archive", []),
            [
                *self.data["recorder_observed_charges"],
                *(
                    item for item in getattr(self.metrics, "data", {}).get("charges", [])
                    if isinstance(item, dict)
                ),
            ],
        )
        await self._sync_curve_store(self.data["recorder_observed_charges_archive"])
        self.data["recorder_capacity_samples"] = self._latest_recorder_capacity_samples
        self.data["recorder_capacity_samples_archive"] = self._merge_capacity_archive(
            self.data.get("recorder_capacity_samples_archive", []),
            self.data["recorder_capacity_samples"],
        )
        latest = max(
            (item.get("startedAt") for item in self.data.get("server_trips_raw", []) if item.get("startedAt")),
            default=None,
        )
        since = None
        parsed = _parse_time(latest)
        if parsed and not _force_full:
            since = (parsed - timedelta(hours=2)).isoformat()

        try:
            result = await async_fetch_historical_trips(
                self._client, self._vehicle, since=since
            )
            incoming = [
                item for item in result.get("trips", [])
                if isinstance(item, dict) and item.get("id")
            ]
            # Full sync means all available pages, not deletion of local history.
            archived = merge_trip_versions(self._trip_archive, incoming)
            if archived != self._trip_archive:
                await self._trip_archive_store.async_save(archived)
            self._trip_archive = archived
            self.data["server_trips_raw"] = sorted(archive_rows(archived), key=_trip_sort_key)
            await self._async_restore_statistics_capacity()
            self._rebuild_canonical()
            try:
                await self._async_monthly_statistics()
            except Exception as err:  # Optional statistics never invalidate canonical history.
                _LOGGER.debug("Could not update SV monthly statistics: %s", err)
                self.data["monthly_consumption"] = []
                self.data["monthly_statistics_source"] = "unavailable"
                self.data["range_calibration"] = {"mode": "unavailable"}
            if self.metrics:
                await self.metrics.async_reconcile_canonical_mileage(
                    self.data.get("trips", [])
                )
            now = dt_util.utcnow().isoformat()
            mode = "incremental" if since else "full"
            self.data.update(
                {
                    "updated_at": now,
                    "last_sync": now,
                    "sync_mode": mode,
                    "sync_metadata": {
                        **self.data.get("sync_metadata", {}),
                        "last_sync": now,
                        "sync_mode": mode,
                    },
                    "error": None,
                }
            )
            self._mark_server_history_ready()
            await self._store.async_save(self._persistable_data())
        except Exception as err:  # Existing canonical data survives API failure.
            self.data["error"] = str(err)
            self.data["server_history_error"] = str(err)
            transient_upstream_unload = (
                isinstance(err, HistoricalTripsTransportUnavailable)
                and str(err) == "upstream_client_shutting_down"
            )
            retryable = transient_upstream_unload or historical_transport_retryable(err)
            reason = (
                "upstream_vehicle_unavailable"
                if transient_upstream_unload
                else (
                    "unsupported_upstream_capability"
                    if isinstance(err, HistoricalTripsTransportUnavailable)
                    else "sync_failed"
                )
            )
            self._mark_server_history_unavailable(
                reason,
                capability=(
                    "unresolved"
                    if transient_upstream_unload
                    else (
                        "unsupported"
                        if isinstance(err, HistoricalTripsTransportUnavailable)
                        else "authenticated_trips_transport"
                    )
                ),
                retryable=retryable,
            )
            _LOGGER.warning("Server trip history unavailable: %s", err)
            await self._async_range_fallback()
            await self._store.async_save(self._persistable_data())

        for entity in self._entities:
            entity.async_write_ha_state()

    @callback
    def _handle_trip_completed(self, event) -> None:
        """Queue one bounded canonical refresh after a local trip finalises."""
        self._queue_auto_reconcile("trip", dict(event.data or {}))

    @callback
    def _handle_charge_completed(self, event) -> None:
        """Queue one bounded canonical refresh after a local charge finalises."""
        self._queue_auto_reconcile("charge", dict(event.data or {}))

    @callback
    def _queue_auto_reconcile(
        self, event_type: str, payload: dict[str, Any]
    ) -> None:
        """Coalesce completion events into one cancellable reconciliation worker."""
        if self._shutdown_requested:
            return
        key = completion_key(event_type, payload)
        self._pending_auto_reconcile[key] = {
            "event_type": event_type,
            "payload": payload,
            "requested_at": dt_util.utcnow().isoformat(),
        }
        self.data["sync_metadata"] = {
            **self.data.get("sync_metadata", {}),
            "auto_reconcile_event_type": event_type,
            "auto_reconcile_requested_at": dt_util.utcnow().isoformat(),
            "auto_reconcile_result": "pending",
            "auto_reconcile_attempt": 0,
        }
        if self._auto_reconcile_task is None or self._auto_reconcile_task.done():
            self._auto_reconcile_task = self.hass.async_create_task(
                self._async_auto_reconcile()
            )

    def _completion_is_represented(self, pending: dict[str, Any]) -> bool:
        return completion_represented(
            str(pending.get("event_type") or ""),
            pending.get("payload") if isinstance(pending.get("payload"), dict) else {},
            trips=[
                item
                for item in self.data.get("canonical_trips", [])
                if isinstance(item, dict)
            ],
            charges=[
                item
                for item in self.data.get("canonical_charges", [])
                if isinstance(item, dict)
            ],
        )

    async def _save_auto_reconcile_metadata(
        self,
        *,
        event_type: str,
        attempt: int,
        result: str,
    ) -> None:
        now = dt_util.utcnow().isoformat()
        self.data["sync_metadata"] = {
            **self.data.get("sync_metadata", {}),
            "auto_reconcile_event_type": event_type,
            "auto_reconcile_completed_at": now,
            "auto_reconcile_attempt": attempt,
            "auto_reconcile_result": result,
        }
        await self._store.async_save(self._persistable_data())
        for entity in self._entities:
            entity.async_write_ha_state()

    async def _async_auto_reconcile(self) -> None:
        """Refresh canonical history after completion with bounded delayed retries."""
        try:
            for attempt, delay_seconds in enumerate(
                AUTO_RECONCILE_DELAYS_SECONDS, start=1
            ):
                await asyncio.sleep(delay_seconds)
                if self._shutdown_requested:
                    return
                if not self._pending_auto_reconcile:
                    return

                pending_before = list(self._pending_auto_reconcile.values())
                event_types = sorted(
                    {
                        str(item.get("event_type") or "")
                        for item in pending_before
                        if item.get("event_type")
                    }
                )
                event_type = "+".join(event_types) or "unknown"

                try:
                    # Normal initialize uses the existing two-hour incremental
                    # overlap and stable-id merge. Manual async_full_sync remains
                    # the explicit all-pages recovery action.
                    await self.async_initialize()
                except asyncio.CancelledError:
                    raise
                except Exception as err:
                    _LOGGER.warning(
                        "Automatic history reconciliation attempt %s failed: %s",
                        attempt,
                        err,
                    )
                    await self._save_auto_reconcile_metadata(
                        event_type=event_type,
                        attempt=attempt,
                        result="sync_failed",
                    )
                    continue

                represented_keys = [
                    key
                    for key, item in self._pending_auto_reconcile.items()
                    if self._completion_is_represented(item)
                ]
                for key in represented_keys:
                    self._pending_auto_reconcile.pop(key, None)

                if not self._pending_auto_reconcile:
                    await self._save_auto_reconcile_metadata(
                        event_type=event_type,
                        attempt=attempt,
                        result="represented",
                    )
                    return

                await self._save_auto_reconcile_metadata(
                    event_type=event_type,
                    attempt=attempt,
                    result="retry_pending",
                )

            if self._pending_auto_reconcile:
                event_types = sorted(
                    {
                        str(item.get("event_type") or "")
                        for item in self._pending_auto_reconcile.values()
                        if item.get("event_type")
                    }
                )
                await self._save_auto_reconcile_metadata(
                    event_type="+".join(event_types) or "unknown",
                    attempt=len(AUTO_RECONCILE_DELAYS_SECONDS),
                    result="exhausted",
                )
                self._pending_auto_reconcile.clear()
        except asyncio.CancelledError:
            raise
        finally:
            self._auto_reconcile_task = None
            # A completion event can arrive during the final await/save window.
            # Do not strand that newly queued event merely because the previous
            # worker was still technically alive when it was queued.
            if self._pending_auto_reconcile and not self._shutdown_requested:
                self._auto_reconcile_task = self.hass.async_create_task(
                    self._async_auto_reconcile()
                )

    def _schedule_reacquisition(self) -> None:
        """Start at most one cancellable delayed resolver worker."""
        if self._reacquire_task is not None and not self._reacquire_task.done():
            return
        self._reacquire_task = self.hass.async_create_task(self._async_reacquire())

    async def _async_reacquire(self) -> None:
        """Retry only the cached upstream lookup with bounded backoff."""
        delay = 5
        try:
            while not self._shutdown_requested:
                await asyncio.sleep(delay)
                if self._shutdown_requested:
                    return
                async with self._initialize_lock:
                    await self._async_initialize_once()
                if not server_history_retry_allowed(
                    self.data.get("server_history_reason"),
                    bool(self.data.get("server_history_retryable")),
                ):
                    return
                delay = min(delay * 2, 300)
        except asyncio.CancelledError:
            raise

    def async_cancel_background_tasks(self) -> None:
        """Cancel delayed background workers and event listeners on unload."""
        self._shutdown_requested = True
        if self._reacquire_task is not None:
            self._reacquire_task.cancel()
        if self._auto_reconcile_task is not None:
            self._auto_reconcile_task.cancel()
        self._pending_auto_reconcile.clear()
        for unsubscribe in self._event_unsubs:
            unsubscribe()
        self._event_unsubs.clear()

    @staticmethod
    def _state_value(state: Any) -> Any:
        return state.state if hasattr(state, "state") else state.get("state")

    @staticmethod
    def _state_time(state: Any) -> datetime | None:
        value = state.last_updated if hasattr(state, "last_updated") else state.get("last_updated")
        return value if isinstance(value, datetime) else _parse_time(value)

    @classmethod
    def _state_rows(cls, states: list[Any]) -> list[tuple[datetime, Any]]:
        rows = [(timestamp, cls._state_value(state)) for state in states if (timestamp := cls._state_time(state))]
        return sorted(rows, key=lambda item: item[0])

    @staticmethod
    def _number_at(rows: list[tuple[datetime, Any]], timestamp: datetime) -> float | None:
        value = next((value for time, value in reversed(rows) if time <= timestamp and _number(value) is not None), None)
        return _number(value)

    @staticmethod
    def _text_at(rows: list[tuple[datetime, Any]], timestamp: datetime) -> str | None:
        value = next((value for time, value in reversed(rows) if time <= timestamp and str(value).strip()), None)
        return str(value) if value is not None else None

    def _statistics_evidence(self):
        """Use the existing per-entry SQLite database, never a new vehicle query."""
        metrics = getattr(self, "metrics", None)
        capabilities = getattr(metrics, "capabilities", {}) or {}
        if capabilities.get("fuel") or not capabilities.get("electric_energy", bool(self.entity_mapping.get("battery"))):
            return None
        evidence = getattr(metrics, "evidence_archive", None)
        return evidence if evidence is not None and getattr(evidence, "started", False) else None

    def _statistics_archive_status(self, **values):
        self.data["statistics_archive"] = {**self.data.get("statistics_archive", {}), **values}

    async def _async_read_stat_observations(self, signal, start, end):
        evidence = self._statistics_evidence()
        entity = self.entity_mapping.get(signal)
        if evidence is None or not entity:
            return []
        try:
            # Include already received, queued observations before reading the
            # committed journal. A failed flush must not destroy old evidence.
            await evidence.async_flush()
            return await self.hass.async_add_executor_job(
                read_statistics_observations, evidence.path, entity, signal, start, end,
            )
        except Exception as err:
            self._statistics_archive_status(status="read_failed")
            _LOGGER.debug("Could not read archived SV statistics signal: %s", err)
            return []

    async def _async_restore_statistics_capacity(self):
        starts = [stamp for row in self.data.get("server_trips_raw", [])
                  if isinstance(row, dict) and (stamp := instant(row.get("startedAt"))) is not None]
        if not starts:
            return False
        observed = await self._async_read_stat_observations(
            "battery_capacity", min(starts) - _MAX_HISTORIC_CAPACITY_AGE, max(starts),
        )
        additions = [{"time": at.isoformat(), "capacity_kwh": value,
                      "observation_source": "ha_evidence_archive"}
                     for at, value in observed if value is not None]
        before = self.data.get("recorder_capacity_samples_archive", [])
        # Preserve existing Recorder evidence for an equal timestamp. Archived
        # HA observations use the same historic capacity/time qualification.
        after = self._merge_capacity_archive(additions, before)
        if after == before:
            return False
        self.data["recorder_capacity_samples_archive"] = after
        return True

    async def _async_load_statistics(self, dataset):
        evidence = self._statistics_evidence()
        if evidence is None:
            return None
        try:
            snapshot = await self.hass.async_add_executor_job(read_statistics_snapshot, evidence.path, dataset)
            if snapshot is not None:
                self._statistics_archive_status(**{dataset + "_trip_count": len(snapshot[0])})
            return snapshot
        except Exception as err:
            self._statistics_archive_status(status="read_failed")
            _LOGGER.debug("Could not restore committed SV statistics cohort: %s", err)
            return None

    async def _async_save_statistics(self, dataset, trips, archive, charges=None):
        # A failed selected-evidence read is not authoritative invalidation of
        # the previous committed server cohort. Wait for a successful read.
        if dataset == "server" and self.data.get("operator_trip_recovery_status") == "read_failed":
            self._statistics_archive_status(status="recovery_read_failed")
            return
        evidence = self._statistics_evidence()
        if evidence is None:
            return
        try:
            count = await self.hass.async_add_executor_job(
                write_statistics_snapshot, evidence.path, dataset, trips, archive, charges,
            )
            self._statistics_archive_status(status="ok", **{dataset + "_trip_count": count})
        except Exception as err:
            # Optional persistence cannot invalidate a successful history sync.
            self._statistics_archive_status(status="write_failed")
            _LOGGER.debug("Could not commit SV statistics cohort: %s", err)

    async def _async_temperature_archive(self, trips: list[dict], dataset="server") -> dict:
        """Combine retained HA observations and exact-boundary associations."""
        entity = self.entity_mapping.get("temperature")
        archive = dict(self.data.get("monthly_temperature_archive", {}))
        intervals = [interval for trip in trips if eligible_trip(trip) and (interval := trip_interval(trip))]
        if intervals:
            snapshot = await self._async_load_statistics(dataset)
            if snapshot is not None:
                for interval in intervals:
                    key = interval_key(interval)
                    retained = snapshot[1].get(key)
                    if retained and retained["seconds"] > archive.get(key, {}).get("seconds", 0):
                        archive[key] = retained
        observations = []
        if entity and intervals:
            try:
                now = dt_util.utcnow()
                history = await get_instance(self.hass).async_add_executor_job(
                    recorder_history.get_significant_states,
                    self.hass, now - timedelta(days=90, minutes=15), now,
                    [entity], None, False, False,
                )
                for state in history.get(entity, []):
                    timestamp = self._state_time(state)
                    attributes = state.attributes if hasattr(state, "attributes") else state.get("attributes", {})
                    if timestamp is not None:
                        observations.append((timestamp, celsius(self._state_value(state), (attributes or {}).get("unit_of_measurement"))))
            except Exception as err:
                _LOGGER.debug("Could not read SV ambient-temperature history: %s", err)
            archived = await self._async_read_stat_observations(
                "temperature", min(i[0] for i in intervals) - timedelta(minutes=15), max(i[1] for i in intervals),
            )
            observations = merge_observations(archived, observations)
        archive = await self.hass.async_add_executor_job(observe_trip_temperatures, trips, observations, archive)
        self.data["monthly_temperature_archive"] = archive
        return archive

    async def _async_calculate_statistics(self, trips, archive, charges, source, storage):
        timezone_name = self.hass.config.time_zone
        self.data["monthly_consumption"] = await self.hass.async_add_executor_job(
            monthly_consumption, trips, archive, timezone_name,
        )
        self.data["monthly_statistics_source"] = source
        model = await self.hass.async_add_executor_job(
            range_calibration, trips, archive, charges, timezone_name,
        )
        self.data["range_calibration"] = {**model, "calibration_source": source, "statistics_storage": storage}
        return model

    async def _async_monthly_statistics(self) -> None:
        """Derive statistics from current canonical rows, or explicitly retained facts."""
        trips = self.data.get("trips", [])
        if not trips and not self.data.get("server_trips_raw"):
            # A successful but empty server response is not a deletion of a
            # previously committed local statistical cohort.
            await self._async_range_fallback()
            return
        archive = await self._async_temperature_archive(trips)
        charges = self.data.get("canonical_charges", [])
        await self._async_calculate_statistics(trips, archive, charges, "server_history", "canonical_archive")
        await self._async_save_statistics("server", trips, archive, charges)

    async def _async_range_fallback(self) -> None:
        """Planning-only fallback; never assert live server-history readiness."""
        from functools import partial
        self.data["monthly_consumption"] = []
        self.data["monthly_statistics_source"] = "unavailable"
        self.data["range_calibration"] = {"mode": "unavailable"}
        try:
            if await self._async_restore_statistics_capacity():
                self._rebuild_canonical()
            trips = self.data.get("trips", [])
            # Canonical archive is authoritative; never combine its rows with
            # an older compact cohort or local live composites.
            if trips or self.data.get("server_trips_raw"):
                archive = await self._async_temperature_archive(trips)
                charges = self.data.get("canonical_charges", [])
                model = await self._async_calculate_statistics(
                    trips, archive, charges, "server_archive", "canonical_archive",
                )
                await self._async_save_statistics("server", trips, archive, charges)
                if model.get("mode") != "unavailable":
                    return
            else:
                snapshot = await self._async_load_statistics("server")
                if snapshot is not None and snapshot[0]:
                    model = await self._async_calculate_statistics(
                        *snapshot, "server_archive", "sqlite_snapshot",
                    )
                    if model.get("mode") != "unavailable":
                        return
            current = getattr(self.metrics, "data", {}).get("trips", [])
            evidence = self._statistics_evidence()
            candidates = current
            if evidence is not None:
                try:
                    await evidence.async_flush()
                    candidates = await self.hass.async_add_executor_job(
                        read_local_trip_evidence, evidence.path, current,
                    )
                except Exception as err:
                    self._statistics_archive_status(status="read_failed")
                    _LOGGER.debug("Could not read archived SV local trips: %s", err)
            local = await self.hass.async_add_executor_job(local_range_trip_rows, candidates)
            archive = await self._async_temperature_archive(local, "local")
            storage = "local_journal" if evidence is not None else "local_observed"
            if candidates:
                await self._async_save_statistics("local", local, archive)
            else:
                snapshot = await self._async_load_statistics("local")
                if snapshot is not None:
                    local, archive, _ = snapshot
                    storage = "sqlite_snapshot"
            # Local-only data can support a scenario, not an asserted fitted
            # model. Monthly server statistics remain a separate cohort.
            model = await self.hass.async_add_executor_job(
                partial(range_calibration, local, archive, None, self.hass.config.time_zone, allow_fit=False),
            )
            self.data["range_calibration"] = {**model, "calibration_source": "local_observed", "statistics_storage": storage}
        except Exception as err:
            _LOGGER.debug("Could not derive SV planning-only range fallback: %s", err)

    async def _async_recorder_charges(self) -> list[dict[str, Any]]:
        """Rebuild observed historical sessions from local Recorder states.

        This is a local read; it neither polls Stellantis nor invents values
        when a Recorder boundary is missing.  Stored live sessions still win
        during canonical merging.
        """
        charging_entity = self.entity_mapping.get("battery_charging")
        soc_entity = self.entity_mapping.get("battery")
        if not charging_entity or not soc_entity:
            self._latest_recorder_capacity_samples = self.data.get("recorder_capacity_samples", [])
            return self.data.get("recorder_observed_charges", [])
        entity_ids = [charging_entity, soc_entity]
        for key in ("battery_capacity", "battery_charging_type", "battery_plugged"):
            if entity_id := self.entity_mapping.get(key):
                entity_ids.append(entity_id)
        try:
            hours = int(self.entry.options.get(OPTION_HISTORY_HOURS, DEFAULT_OPTIONS[OPTION_HISTORY_HOURS]))
            now = dt_util.utcnow()
            start = now - timedelta(hours=max(24, min(hours, 24 * 90)))
            history = await get_instance(self.hass).async_add_executor_job(
                recorder_history.get_significant_states,
                self.hass,
                start,
                now,
                entity_ids,
                None,
                True,
                False,
            )
        except Exception as err:  # Recorder is optional; retain last good cache.
            _LOGGER.debug("Could not read SV Recorder charge history: %s", err)
            self._latest_recorder_capacity_samples = self.data.get("recorder_capacity_samples", [])
            return self.data.get("recorder_observed_charges", [])

        charging = self._state_rows(history.get(charging_entity, []))
        plug_entity = self.entity_mapping.get("battery_plugged")
        plug_rows = self._state_rows(history.get(plug_entity, [])) if plug_entity else []
        if plug_rows:
            coverage_start = max(start, plug_rows[0][0])
            self.data["plug_connection_windows"] = merge_plug_window_archive(
                self.data.get("plug_connection_windows", []),
                confirmed_plug_windows(plug_rows, coverage_start, now),
                coverage_start,
            )
        soc = self._state_rows(history.get(soc_entity, []))
        capacity = self._state_rows(history.get(self.entity_mapping.get("battery_capacity"), []))
        self._latest_recorder_capacity_samples = [
            {"time": timestamp.isoformat(), "capacity_kwh": value}
            for timestamp, value in capacity
            if _number(value) is not None and _number(value) > 0
        ]
        modes = self._state_rows(history.get(self.entity_mapping.get("battery_charging_type"), []))
        intervals: list[tuple[datetime, datetime]] = []
        active_start: datetime | None = None
        seen_state = False
        for timestamp, value in charging:
            state = str(value).lower()
            if state == "on":
                if active_start is None:
                    # Do not claim a full session that was already active at
                    # the start of the queried Recorder range.
                    active_start = timestamp if seen_state else None
                seen_state = True
            elif state == "off":
                if active_start and timestamp > active_start:
                    intervals.append((active_start, timestamp))
                active_start = None
                seen_state = True

        merged_intervals: list[list[datetime]] = []
        for begin, finish in intervals:
            if merged_intervals and begin - merged_intervals[-1][1] <= timedelta(minutes=3):
                merged_intervals[-1][1] = finish
            else:
                merged_intervals.append([begin, finish])

        sessions: list[dict[str, Any]] = []
        for begin, finish in merged_intervals:
            start_soc, end_soc = self._number_at(soc, begin), self._number_at(soc, finish)
            if start_soc is None or end_soc is None:
                continue
            session_capacity = _capacity(self._number_at(capacity, begin))
            if session_capacity is None and self.metrics:
                session_capacity, _source = self.metrics.battery_capacity()
            duration = max(1, round((finish - begin).total_seconds()))
            energy = (
                round(max(0, end_soc - start_soc) * session_capacity / 100, 3)
                if session_capacity is not None
                else None
            )
            samples = [
                {
                    "source_time": timestamp.isoformat(),
                    "received_at": timestamp.isoformat(),
                    "timestamp_source": "home_assistant_recorder",
                    "time": timestamp.isoformat(),
                    "soc": value,
                    "capacity_kwh": session_capacity,
                    "residual_kwh": None,
                    "charging_rate_kmh": None,
                    "derived_power_kw": None,
                    "power_source": None,
                }
                for timestamp, value in soc
                if begin <= timestamp <= finish and _number(value) is not None
            ]
            average_power = (
                round(energy / (duration / 3600), 2) if energy is not None else None
            )
            sessions.append(
                {
                    "id": f"recorder:{begin.isoformat()}",
                    "start_time": begin.isoformat(),
                    "end_time": finish.isoformat(),
                    "duration_seconds": duration,
                    "soc_start": start_soc,
                    "soc_end": end_soc,
                    "capacity_kwh": session_capacity,
                    "energy_kwh": energy,
                    "average_power_kw": average_power,
                    "maximum_power_kw": None,
                    "charge_type": _charge_type(self._text_at(modes, begin), average_power),
                    "samples": samples,
                    "estimated": True,
                }
            )
        return sessions

    def _resolve_upstream(self):
        from homeassistant.helpers import device_registry as dr

        vin = vehicle_vin(self.hass, self.entry)
        if not vin:
            return None, None

        device_id = self.entry.data.get("vehicle_device_id")
        device = dr.async_get(self.hass).async_get(device_id) if device_id else None

        config_entries = getattr(self.hass, "config_entries", None)
        if config_entries is None:
            return None, None
        async_entries = getattr(config_entries, "async_entries", None)
        if not callable(async_entries):
            return None, None
        upstream_entries = [
            upstream_entry
            for upstream_entry in async_entries(UPSTREAM_DOMAIN)
            if getattr(upstream_entry, "domain", None) == UPSTREAM_DOMAIN
        ]
        legacy_clients = self.hass.data.get(UPSTREAM_DOMAIN, {})
        preferred_entry_ids = set(getattr(device, "config_entries", ()) or ())
        primary_entry_id = getattr(device, "primary_config_entry", None)
        if primary_entry_id:
            preferred_entry_ids.add(primary_entry_id)
        return resolve_loaded_upstream(
            upstream_entries,
            vin,
            legacy_clients,
            preferred_entry_ids,
        )

    def current_upstream_heartbeat(self) -> datetime | None:
        """Return the newest cached vehicle-data source timestamp, without I/O."""
        client, _vehicle = self._resolve_upstream()
        vin = vehicle_vin(self.hass, self.entry)
        if client is None or not vin:
            return None
        payload = get_upstream_coordinator_data(client, vin)
        return freshest_upstream_timestamp(payload) if payload else None

    @staticmethod
    def _public_vehicle_info(vehicle: dict[str, Any]) -> dict[str, Any]:
        return {
            "vehicle_id": vehicle.get("vehicle_id") or vehicle.get("id"),
            "vin": vehicle.get("vin"),
            "brand": vehicle.get("brand"),
            "motorization": vehicle.get("motorization"),
            "picture": vehicle.get("picture"),
            "picture_count": len(vehicle.get("pictures", [])) if isinstance(vehicle.get("pictures"), list) else 0,
            "pictures": vehicle.get("pictures", []),
            "links": vehicle.get("_links", {}),
        }

    @staticmethod
    def _public_maintenance_info(maintenance: dict[str, Any] | None) -> dict[str, Any]:
        """Normalize the optional Stellantis maintenance HAL resource."""
        if not isinstance(maintenance, dict) or not maintenance:
            return {"available": False}
        return {
            "available": True,
            "created_at": maintenance.get("createdAt"),
            "updated_at": maintenance.get("updatedAt"),
            "days_remaining": maintenance.get("daysBeforeMaintenance"),
            "mileage_remaining_km": maintenance.get("mileageBeforeMaintenance"),
        }
