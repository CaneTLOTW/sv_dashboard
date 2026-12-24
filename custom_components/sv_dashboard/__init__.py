"""SV Dashboard config-entry setup and bundled frontend registration."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store

from .capacity import VehicleMetricsManager
from .const import (
    CONF_VEHICLE_DEVICE_ID,
    CONF_VEHICLE_SLUG,
    CONF_VEHICLE_VIN,
    DOMAIN,
    FRONTEND_RESOURCE_URLS,
    FRONTEND_URL,
    FRONTEND_VERSION,
    HERO_BOOTSTRAP_URL,
    LEGACY_FRONTEND_RESOURCE_URLS,
    PLATFORMS,
)
from .coordinator import SvDashboardCoordinator
from .dashboard import async_ensure_dashboard, async_remove_dashboard_marker
from .entity_identity import (
    async_migrate_package_entity_ids,
    async_repair_vehicle_reference,
    vehicle_vin,
)
from .fuel_history import FuelHistoryManager, async_register_fuel_history_websocket
from .notifications import VehicleNotificationManager
from .server_history import ServerHistoryManager
from .gps_archive import GpsArchive
from .telemetry_archive import TelemetryArchive
from .vehicle_audit import async_register_vehicle_audit_websocket
from .vehicle_diagnostics import async_register_vehicle_diagnostics_websocket
from .departure_planning import DeparturePlanning, async_register_departure_planning_websocket

type SvDashboardConfigEntry = ConfigEntry

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


_HERO_BOOTSTRAP_MARKER = f"{DOMAIN}_hero_bootstrap_registered"


def _register_hero_bootstrap(hass: HomeAssistant) -> None:
    """Load the import-free public Hero shell before Lovelace resources."""
    if not hass.data.get(_HERO_BOOTSTRAP_MARKER):
        add_extra_js_url(hass, HERO_BOOTSTRAP_URL)
        hass.data[_HERO_BOOTSTRAP_MARKER] = True


def _unregister_hero_bootstrap_if_unused(hass: HomeAssistant, removed_entry_id: str) -> None:
    """Remove only our global extra module after the last entry is deleted."""
    if any(entry.entry_id != removed_entry_id for entry in hass.config_entries.async_entries(DOMAIN)):
        return
    if hass.data.pop(_HERO_BOOTSTRAP_MARKER, False):
        remove_extra_js_url(hass, HERO_BOOTSTRAP_URL)


async def _async_register_frontend_resource(hass: HomeAssistant) -> None:
    """Keep exactly one package-owned Lovelace resource registered.

    Internal package JavaScript remains available through static paths and is
    imported by ``frontend.js``. Older installations registered several SV
    modules independently; remove only those package-owned legacy entries so
    Home Assistant no longer has competing load points/orderings.
    """
    lovelace = hass.data.get("lovelace")
    if lovelace is None or getattr(lovelace, "resource_mode", "storage") != "storage":
        _LOGGER.warning(
            "Lovelace resource storage is unavailable; add %s manually",
            FRONTEND_URL,
        )
        return

    async def _register_when_ready(_now: Any) -> None:
        if not lovelace.resources.loaded:
            async_call_later(hass, 5, _register_when_ready)
            return

        existing_items = list(lovelace.resources.async_items())
        existing = {
            item["url"].split("?", 1)[0]: item
            for item in existing_items
            if item.get("url")
        }

        for legacy_url in LEGACY_FRONTEND_RESOURCE_URLS:
            if legacy_url == FRONTEND_URL:
                continue
            legacy = existing.get(legacy_url)
            if legacy is None:
                continue
            await lovelace.resources.async_delete_item(legacy["id"])
            _LOGGER.info("Removed legacy SV Dashboard resource %s", legacy_url)

        for resource_url in FRONTEND_RESOURCE_URLS:
            expected_url = f"{resource_url}?v={FRONTEND_VERSION}"
            resource = existing.get(resource_url)
            if resource is None:
                await lovelace.resources.async_create_item(
                    {"res_type": "module", "url": expected_url}
                )
                _LOGGER.info("Registered SV Dashboard resource %s", expected_url)
            elif resource["url"] != expected_url or resource.get("type") != "module":
                await lovelace.resources.async_update_item(
                    resource["id"], {"res_type": "module", "url": expected_url}
                )
                _LOGGER.info("Updated SV Dashboard resource %s", expected_url)

    await _register_when_ready(0)


async def async_setup(hass: HomeAssistant, _config: dict) -> bool:
    """Set up static frontend assets exactly once."""
    if DOMAIN in hass.data:
        return True

    static_dir = Path(__file__).parent / "static"
    static_paths = await hass.async_add_executor_job(
        lambda: sorted(path.name for path in static_dir.glob("*.js"))
    )
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                f"/sv_dashboard/{filename}",
                str(static_dir / filename),
                cache_headers=False,
            )
            for filename in static_paths
        ]
    )
    _register_hero_bootstrap(hass)
    await _async_register_frontend_resource(hass)
    hass.data[DOMAIN] = {}
    async_register_fuel_history_websocket(hass)
    async_register_vehicle_audit_websocket(hass)
    async_register_vehicle_diagnostics_websocket(hass)
    async_register_departure_planning_websocket(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: SvDashboardConfigEntry) -> bool:
    """Migrate beta config-entry identity from HA device id to stable VIN."""
    if entry.version > 2:
        return False
    async_repair_vehicle_reference(hass, entry)
    data = dict(entry.data)
    vin = vehicle_vin(hass, entry)
    if vin:
        data[CONF_VEHICLE_VIN] = vin
    identity = vin or data.get(CONF_VEHICLE_DEVICE_ID) or entry.entry_id
    desired_unique_id = f"{DOMAIN}_{identity}"
    conflict = next(
        (
            candidate
            for candidate in hass.config_entries.async_entries(DOMAIN)
            if candidate.entry_id != entry.entry_id
            and candidate.unique_id == desired_unique_id
        ),
        None,
    )
    kwargs = {"data": data, "version": 2}
    if conflict is None:
        kwargs["unique_id"] = desired_unique_id
    else:
        _LOGGER.warning(
            "Keeping existing SV config-entry unique id because %s is already owned by %s",
            desired_unique_id,
            conflict.entry_id,
        )
    hass.config_entries.async_update_entry(entry, **kwargs)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: SvDashboardConfigEntry
) -> bool:
    """Set up one selected upstream Stellantis vehicle."""
    _register_hero_bootstrap(hass)
    async_repair_vehicle_reference(hass, entry)
    async_migrate_package_entity_ids(hass, entry)

    coordinator = SvDashboardCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    metrics = VehicleMetricsManager(
        hass,
        entry,
        coordinator.data["entity_mapping"],
        coordinator.data.get("capabilities"),
    )
    evidence = TelemetryArchive(hass, entry, coordinator.data["entity_mapping"])
    coordinator.evidence_archive = evidence
    metrics.evidence_archive = evidence
    try:
        await evidence.async_start()
    except Exception:
        evidence.error = "startup_failed"
        _LOGGER.exception("Could not start SV evidence archive; existing data retained")
    await metrics.async_initialize()
    coordinator.metrics = metrics

    server_history = ServerHistoryManager(
        hass, entry, coordinator.data["entity_mapping"], metrics
    )
    coordinator.server_history = server_history
    metrics.server_history = server_history

    fuel_history = FuelHistoryManager(
        hass, entry, coordinator.data["entity_mapping"], metrics
    )
    coordinator.fuel_history = fuel_history
    await fuel_history.async_initialize()

    server_history_task = hass.async_create_task(server_history.async_initialize())
    entry.async_on_unload(server_history_task.cancel)
    entry.async_on_unload(server_history.async_cancel_background_tasks)

    notifications = VehicleNotificationManager(
        hass,
        entry,
        coordinator.data["entity_mapping"],
        metrics,
        server_history=server_history,
    )
    notifications.evidence_archive = evidence
    await notifications.async_initialize()
    coordinator.notifications = notifications

    coordinator.departure_planning = None
    try:
        planning = DeparturePlanning(hass, entry)
        planning.evidence_archive = evidence
        await planning.async_initialize()
        coordinator.departure_planning = planning
        planning.async_start(notifications, coordinator)
    except Exception:
        _LOGGER.exception("Could not load SV departure planning; existing store retained")

    hass.data[DOMAIN][entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.gps_archive = GpsArchive(hass, entry, coordinator)
    metrics.gps_archive = coordinator.gps_archive
    try:
        await coordinator.gps_archive.async_start()
    except Exception:
        _LOGGER.exception("Could not load SV GPS archive; existing store retained")

    await notifications.async_refresh_entities()

    async def _refresh_control_mapping(_now: Any) -> None:
        await notifications.async_refresh_entities()

    entry.async_on_unload(async_call_later(hass, 1, _refresh_control_mapping))

    coordinator.data["dashboard_url_path"] = await async_ensure_dashboard(hass, entry)
    await notifications.async_refresh_entities()
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: SvDashboardConfigEntry
) -> bool:
    """Unload a selected vehicle without touching its upstream integration."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        coordinator = hass.data[DOMAIN][entry.entry_id]
        if coordinator.server_history is not None:
            coordinator.server_history.async_cancel_background_tasks()
        if getattr(coordinator, "gps_archive", None) is not None:
            await coordinator.gps_archive.async_shutdown()
        await coordinator.fuel_history.async_shutdown()
        if coordinator.departure_planning is not None:
            await coordinator.departure_planning.async_shutdown()
        await coordinator.notifications.async_shutdown()
        await coordinator.metrics.async_shutdown()
        if getattr(coordinator, "evidence_archive", None) is not None:
            await coordinator.evidence_archive.async_shutdown()
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unloaded


async def async_remove_entry(
    hass: HomeAssistant, entry: SvDashboardConfigEntry
) -> None:
    """Remove only package-owned persisted state for a deleted config entry."""
    slug = entry.data[CONF_VEHICLE_SLUG]
    await Store(hass, 1, f"{DOMAIN}_{slug}_metrics").async_remove()
    await Store(hass, 1, f"{DOMAIN}_{slug}_server_history").async_remove()
    await Store(hass, 1, f"{DOMAIN}_{slug}_charge_curves").async_remove()
    await Store(hass, 1, f"{DOMAIN}_{slug}_notifications").async_remove()
    await Store(hass, 1, f"{DOMAIN}_{slug}_fuel_history").async_remove()
    await Store(hass, 1, f"{DOMAIN}_{slug}_departure_plans").async_remove()
    await async_remove_dashboard_marker(hass, entry.entry_id)
    _unregister_hero_bootstrap_if_unused(hass, entry.entry_id)


async def _async_reload_entry(
    hass: HomeAssistant, entry: SvDashboardConfigEntry
) -> None:
    """Apply changed module options."""
    await hass.config_entries.async_reload(entry.entry_id)
