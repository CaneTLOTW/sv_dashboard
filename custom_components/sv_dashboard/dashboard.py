"""Safe creation and metadata sync of package-owned Lovelace dashboards."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from homeassistant.components import frontend, websocket_api
from homeassistant.components.lovelace import dashboard as lovelace_dashboard
from homeassistant.components.lovelace.const import (
    LOVELACE_DATA,
    MODE_STORAGE,
    ConfigNotFound,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store
from homeassistant.util import slugify

from .capabilities import POWERTRAIN_ELECTRIC, POWERTRAIN_HYBRID
from .const import (
    AUTO_DASHBOARD_STORAGE_VERSION,
    AUTO_DASHBOARD_STRATEGY,
    CONF_VEHICLE_DEVICE_ID,
    DOMAIN,
    LEGACY_AUTO_DASHBOARD_STRATEGY,
    OPTION_DASHBOARD_NAME,
)

_LOGGER = logging.getLogger(__name__)
_DASHBOARD_LOCK_KEY = f"{DOMAIN}_dashboard_lock"
_METADATA_KEYS = ("title", "icon", "show_in_sidebar", "require_admin")

_BRAND_BY_MANUFACTURER = {
    "mycitroen": "Citroën",
    "mypeugeot": "Peugeot",
    "myopel": "Opel",
    "myds": "DS",
    "myvauxhall": "Vauxhall",
}


def _store(hass, entry_id: str) -> Store[dict[str, Any]]:
    """Return the small per-entry marker store for dashboard onboarding."""
    return Store(
        hass,
        AUTO_DASHBOARD_STORAGE_VERSION,
        f"{DOMAIN}_{entry_id}_dashboard",
    )


def vehicle_brand_for_entry(hass, entry) -> str:
    """Resolve the user-facing Stellantis brand from the upstream device.

    Stellantis Vehicles registers the selected mobile app (for example
    ``MyCitroen`` or ``MyDS``) as the device manufacturer. That is a stable
    source for dashboard naming and does not depend on localized entity IDs or
    on a model-name lookup that is not consistently exposed by the API.
    """
    device_id = entry.data.get(CONF_VEHICLE_DEVICE_ID)
    device = dr.async_get(hass).async_get(device_id) if device_id else None
    raw = str(getattr(device, "manufacturer", "") or "").strip()
    if not raw:
        return "Stellantis"
    known = _BRAND_BY_MANUFACTURER.get(raw.casefold())
    if known:
        return known
    # Preserve a future upstream brand instead of hard-coding an SV fallback.
    return raw[2:] if raw.casefold().startswith("my") and len(raw) > 2 else raw


def _brand_entries(hass, brand: str) -> list[Any]:
    """Return package entries of the same resolved brand in stable order."""
    entries = [
        candidate
        for candidate in hass.config_entries.async_entries(DOMAIN)
        if vehicle_brand_for_entry(hass, candidate) == brand
    ]
    return sorted(entries, key=lambda candidate: candidate.entry_id)


def dashboard_title_for_entry(hass, entry) -> str:
    """Return the visible brand-aware title for one generated dashboard.

    A user-provided name always wins. Otherwise a single vehicle uses just the
    brand. Multiple package entries of the same brand are numbered without
    changing their technical vehicle identity.
    """
    configured = str(entry.options.get(OPTION_DASHBOARD_NAME, "")).strip()
    if configured:
        return configured

    brand = vehicle_brand_for_entry(hass, entry)
    same_brand = _brand_entries(hass, brand)
    if len(same_brand) <= 1:
        return brand
    try:
        ordinal = same_brand.index(entry) + 1
    except ValueError:
        return brand
    return f"{brand} ({ordinal})"


def _dashboard_url_base_for_entry(hass, entry) -> str:
    """Return a generic brand-based base path for package dashboards."""
    brand = slugify(vehicle_brand_for_entry(hass, entry), separator="-") or "stellantis"
    return f"{brand}-dashboard"


def dashboard_icon_for_entry(hass, entry) -> str:
    """Return an icon matching the resolved vehicle powertrain."""
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    powertrain = getattr(coordinator, "data", {}).get("powertrain") if coordinator else None
    return (
        "mdi:car-electric"
        if powertrain in {POWERTRAIN_ELECTRIC, POWERTRAIN_HYBRID}
        else "mdi:car"
    )


def _dashboard_lock(hass) -> asyncio.Lock:
    """Serialize SV setup and metadata changes across all vehicle entries."""
    return hass.data.setdefault(_DASHBOARD_LOCK_KEY, asyncio.Lock())


def _native_dashboard_collection(hass):
    """Get Core's existing catalog, never create a second whole-catalog writer.

    Lovelace does not expose a public collection getter. Its registered list
    handler retains the native collection owner on supported Core versions.
    Keep this compatibility adapter narrow and fail closed if Core changes it.
    The handler is not invoked, and the collection must not be reloaded.
    """
    registration = hass.data.get(websocket_api.DOMAIN, {}).get(
        "lovelace/dashboards/list"
    )
    if not isinstance(registration, (tuple, list)) or not registration:
        return None
    owner = getattr(registration[0], "__self__", None)
    if not isinstance(owner, lovelace_dashboard.DashboardsCollectionWebSocket):
        return None
    collection = getattr(owner, "storage_collection", None)
    if not isinstance(collection, lovelace_dashboard.DashboardsCollection):
        return None
    return collection


def _safe_storage_path(value: Any) -> bool:
    """Reject corrupt marker paths before they can select a storage key."""
    return isinstance(value, str) and bool(
        re.fullmatch(r"[a-z0-9][a-z0-9_-]*", value)
    )


def _catalog_item(dashboards, url_path: str) -> dict[str, Any] | None:
    return next(
        (item for item in dashboards.async_items() if item.get("url_path") == url_path),
        None,
    )


def _compatible_panel(hass, url_path: str) -> bool:
    """An occupied route must belong to a storage-mode Lovelace panel."""
    panel = hass.data.get(frontend.DATA_PANELS, {}).get(url_path)
    return panel is None or (
        panel.component_name == "lovelace"
        and isinstance(panel.config, dict)
        and panel.config.get("mode") == MODE_STORAGE
    )


def _registration_unchanged(hass, dashboards, item, runtime) -> bool:
    """Recheck native UI changes after a payload/marker read has yielded."""
    url_path = item["url_path"]
    current_runtime = hass.data[LOVELACE_DATA].dashboards.get(url_path)
    return (
        _catalog_item(dashboards, url_path) == item
        and (current_runtime is None or current_runtime is runtime)
        and _compatible_panel(hass, url_path)
    )


def _configuration_kind(config: Any, entry_id: str) -> str | None:
    """Classify an owned payload without taking over a different strategy."""
    if not isinstance(config, dict):
        return None
    if "strategy" not in config:
        return "custom" if isinstance(config.get("views"), list) else None
    strategy = config["strategy"]
    if (
        isinstance(strategy, dict)
        and strategy.get("type")
        in {AUTO_DASHBOARD_STRATEGY, LEGACY_AUTO_DASHBOARD_STRATEGY}
        and strategy.get("entry_id") == entry_id
    ):
        return "generated"
    return None


def _available_dashboard_url_path(hass, entry, dashboards) -> str:
    """Return the first free stable brand path without touching user panels."""
    lovelace = hass.data.get(LOVELACE_DATA)
    base = _dashboard_url_base_for_entry(hass, entry)
    candidate = base
    suffix = 2
    while (
        (lovelace is not None and candidate in lovelace.dashboards)
        or frontend.async_panel_exists(hass, candidate)
        or _catalog_item(dashboards, candidate) is not None
        or any(item["id"] == slugify(candidate) for item in dashboards.async_items())
    ):
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


async def async_remove_dashboard_marker(hass, entry_id: str) -> None:
    """Delete only the package's onboarding marker, never a user dashboard."""
    async with _dashboard_lock(hass):
        await _store(hass, entry_id).async_remove()


async def _async_matching_strategy_url_path(hass, entry_id: str) -> str | None:
    """Return the URL path of a dashboard already targeting this entry."""
    lovelace = hass.data.get(LOVELACE_DATA)
    if lovelace is None:
        return None

    package_entry_count = len(hass.config_entries.async_entries(DOMAIN))
    for url_path, dashboard in list(lovelace.dashboards.items()):
        if (
            not isinstance(url_path, str)
            or not frontend.async_panel_exists(hass, url_path)
        ):
            continue
        try:
            dashboard_config = await dashboard.async_load(False)
        except HomeAssistantError:
            continue
        if not isinstance(dashboard_config, dict):
            continue
        strategy = dashboard_config.get("strategy")
        if not isinstance(strategy, dict) or strategy.get("type") not in {
            AUTO_DASHBOARD_STRATEGY,
            LEGACY_AUTO_DASHBOARD_STRATEGY,
        }:
            continue
        selected_entry = strategy.get("entry_id")
        if selected_entry == entry_id:
            return url_path
        if selected_entry is None and package_entry_count == 1:
            return url_path
    return None


async def _async_save_marker(hass, entry, marker, item) -> None:
    """Remember ownership and visibility without changing the catalog payload."""
    updated = {
        **marker,
        "handled": True,
        "url_path": item["url_path"],
        "dashboard_id": item["id"],
        "metadata": {key: item[key] for key in _METADATA_KEYS if key in item},
    }
    if updated != marker:
        await _store(hass, entry.entry_id).async_save(updated)
        marker.clear()
        marker.update(updated)


def _recovery_metadata(hass, entry, marker, *, recovering: bool) -> dict[str, Any]:
    """Restore known flags; do not broaden unknown legacy access restrictions."""
    remembered = marker.get("metadata")
    remembered = remembered if isinstance(remembered, dict) else {}
    return {
        "title": remembered.get("title") or dashboard_title_for_entry(hass, entry),
        "icon": remembered.get("icon") or dashboard_icon_for_entry(hass, entry),
        "show_in_sidebar": (
            remembered["show_in_sidebar"]
            if isinstance(remembered.get("show_in_sidebar"), bool)
            else True
        ),
        "require_admin": (
            remembered["require_admin"]
            if isinstance(remembered.get("require_admin"), bool)
            else recovering
        ),
    }


async def _async_owned_dashboard(hass, entry, marker, dashboards, *, recovering: bool):
    """Ensure an owned catalog item, payload and panel agree at the saved URL.

    Catalog entries and dashboard payloads are stored separately. In particular,
    a missing catalog entry is not permission to overwrite an orphaned payload.
    Only a genuinely absent payload gets the initial strategy configuration.
    """
    url_path = marker.get("url_path")
    if not _safe_storage_path(url_path):
        _LOGGER.warning("Invalid saved dashboard path; automatic recovery skipped")
        return None
    if not _compatible_panel(hass, url_path):
        _LOGGER.warning("Dashboard route /%s belongs to another panel; left unchanged", url_path)
        return None

    lovelace = hass.data[LOVELACE_DATA]
    item = _catalog_item(dashboards, url_path)
    runtime = lovelace.dashboards.get(url_path)
    if item is None:
        # A running dashboard without a native catalog item may still be owned
        # by a legacy writer. Never unregister a live panel to force a create.
        if runtime is not None or frontend.async_panel_exists(hass, url_path):
            _LOGGER.warning("Dashboard /%s has no native catalog entry; recovery deferred", url_path)
            return None
        expected_id = slugify(url_path)
        saved_id = marker.get("dashboard_id", expected_id)
        if saved_id != expected_id or any(
            candidate["id"] == expected_id for candidate in dashboards.async_items()
        ):
            _LOGGER.warning("Dashboard storage identity conflict at /%s; left unchanged", url_path)
            return None
        metadata = _recovery_metadata(hass, entry, marker, recovering=recovering)
        proposed = {**metadata, "url_path": url_path}
        probe = lovelace_dashboard.LovelaceStorage(
            hass, {**proposed, "id": expected_id}
        )
        try:
            config = await probe.async_load(False)
        except ConfigNotFound:
            config = None
        else:
            if not recovering or _configuration_kind(config, entry.entry_id) is None:
                _LOGGER.warning("Existing dashboard payload at /%s is not owned by this entry", url_path)
                return None
        # The payload read yields. Core's UI may have claimed this identity
        # meanwhile, so check the live collection again before creating.
        if (
            _catalog_item(dashboards, url_path) is not None
            or any(candidate["id"] == expected_id for candidate in dashboards.async_items())
            or url_path in lovelace.dashboards
            or frontend.async_panel_exists(hass, url_path)
        ):
            _LOGGER.warning("Dashboard /%s changed during recovery; retry on reload", url_path)
            return None
        item = await dashboards.async_create_item(proposed)
        runtime = lovelace.dashboards.get(url_path)
        if item["id"] != expected_id or not isinstance(
            runtime, lovelace_dashboard.LovelaceStorage
        ):
            _LOGGER.warning("Core did not register the expected dashboard at /%s", url_path)
            return None
        # Persist ownership before initializing the payload so a failed save can
        # be retried without creating a duplicate at a different URL.
        await _async_save_marker(hass, entry, marker, item)
        _LOGGER.info("%s SV dashboard catalog entry at /%s", "Restored" if recovering else "Created", url_path)
    else:
        saved_id = marker.get("dashboard_id", item["id"])
        if saved_id != item["id"] or not _safe_storage_path(item["id"]):
            _LOGGER.warning("Dashboard storage identity changed at /%s; left unchanged", url_path)
            return None
        if item.get("mode", MODE_STORAGE) != MODE_STORAGE:
            return None
        if runtime is not None and (
            not isinstance(runtime, lovelace_dashboard.LovelaceStorage)
            or not isinstance(runtime.config, dict)
            or runtime.config.get("id") != item["id"]
        ):
            _LOGGER.warning("Dashboard runtime conflict at /%s; left unchanged", url_path)
            return None
        if runtime is None:
            runtime = lovelace_dashboard.LovelaceStorage(hass, item)

    try:
        config = await runtime.async_load(False)
    except ConfigNotFound:
        config = None
    if not _registration_unchanged(hass, dashboards, item, runtime):
        _LOGGER.warning("Dashboard /%s changed while being checked; left unchanged", url_path)
        return None
    if config is not None and _configuration_kind(config, entry.entry_id) is None:
        _LOGGER.warning("Dashboard /%s now has another strategy or vehicle; left unchanged", url_path)
        return None

    # Rebind a missing runtime object only after its payload has been checked.
    if url_path not in lovelace.dashboards:
        lovelace.dashboards[url_path] = runtime
    if not frontend.async_panel_exists(hass, url_path):
        frontend.async_register_built_in_panel(
            hass,
            "lovelace",
            frontend_url_path=url_path,
            require_admin=item["require_admin"],
            show_in_sidebar=item["show_in_sidebar"],
            sidebar_title=item["title"],
            sidebar_icon=item.get("icon", "mdi:lovelace"),
            config={"mode": MODE_STORAGE},
        )
    await _async_save_marker(hass, entry, marker, item)
    # Marker persistence yields to the native UI. Read the current payload
    # again before seeding or migrating; a user may have edited it meanwhile.
    try:
        config = await runtime.async_load(False)
    except ConfigNotFound:
        config = None
    if not _registration_unchanged(hass, dashboards, item, runtime):
        return None
    if config is not None and _configuration_kind(config, entry.entry_id) is None:
        return None
    if config is None:
        await runtime.async_save(
            {"strategy": {"type": AUTO_DASHBOARD_STRATEGY, "entry_id": entry.entry_id}}
        )
    elif _configuration_kind(config, entry.entry_id) == "generated":
        strategy = config["strategy"]
        if strategy["type"] == LEGACY_AUTO_DASHBOARD_STRATEGY:
            await runtime.async_save(
                {**config, "strategy": {**strategy, "type": AUTO_DASHBOARD_STRATEGY}}
            )
            _LOGGER.info("Repaired the SV Dashboard strategy at /%s", url_path)
    return url_path


async def _async_sync_generated_dashboard_metadata(hass, entry, marker, dashboards) -> None:
    """Update only a proven owned strategy using Core's existing collection."""
    url_path = marker.get("url_path")
    lovelace = hass.data.get(LOVELACE_DATA)
    if not _safe_storage_path(url_path) or lovelace is None:
        return
    if not _compatible_panel(hass, url_path):
        return
    item = _catalog_item(dashboards, url_path)
    runtime = lovelace.dashboards.get(url_path)
    if (
        item is None
        or not isinstance(runtime, lovelace_dashboard.LovelaceStorage)
        or not isinstance(runtime.config, dict)
        or runtime.config.get("id") != item["id"]
        or marker.get("dashboard_id", item["id"]) != item["id"]
    ):
        return
    try:
        config = await runtime.async_load(False)
    except HomeAssistantError:
        return
    if not _registration_unchanged(hass, dashboards, item, runtime):
        return
    if _configuration_kind(config, entry.entry_id) != "generated":
        return

    desired_title = dashboard_title_for_entry(hass, entry)
    desired_icon = dashboard_icon_for_entry(hass, entry)
    if item.get("title") != desired_title or item.get("icon") != desired_icon:
        item = await dashboards.async_update_item(
            item["id"], {"title": desired_title, "icon": desired_icon}
        )
        _LOGGER.info("Updated dashboard title at /%s to %s", url_path, desired_title)
    await _async_save_marker(hass, entry, marker, item)


async def _async_sync_all_metadata(hass, dashboards) -> None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        marker = await _store(hass, entry.entry_id).async_load() or {}
        await _async_sync_generated_dashboard_metadata(hass, entry, marker, dashboards)


async def async_sync_generated_dashboard_metadata(hass) -> None:
    """Synchronize titles without starting an independent catalog writer."""
    async with _dashboard_lock(hass):
        if hass.config.recovery_mode:
            return
        dashboards = _native_dashboard_collection(hass)
        if dashboards is None:
            _LOGGER.warning("Native Lovelace dashboard collection unavailable; metadata unchanged")
            return
        await _async_sync_all_metadata(hass, dashboards)


async def _async_ensure_dashboard(hass, entry) -> str | None:
    if hass.config.recovery_mode:
        _LOGGER.warning("Home Assistant is in recovery mode; dashboard writes skipped")
        return None
    lovelace = hass.data.get(LOVELACE_DATA)
    if lovelace is None:
        _LOGGER.warning("Lovelace is not ready; dashboard was not created yet")
        return None
    marker_store = _store(hass, entry.entry_id)
    marker = await marker_store.async_load() or {}
    if marker.get("handled"):
        if "url_path" not in marker:
            # Adoption never grants ownership of a user's own dashboard.
            return await _async_matching_strategy_url_path(hass, entry.entry_id)
    else:
        matching = await _async_matching_strategy_url_path(hass, entry.entry_id)
        if matching is not None:
            await marker_store.async_save(
                {"handled": True, "reason": "existing_strategy", "navigation_url_path": matching}
            )
            return matching

    dashboards = _native_dashboard_collection(hass)
    if dashboards is None:
        _LOGGER.warning("Native Lovelace dashboard collection unavailable; dashboard unchanged")
        return None
    recovering = bool(marker.get("handled"))
    if not recovering:
        marker = {"url_path": _available_dashboard_url_path(hass, entry, dashboards)}
    url_path = await _async_owned_dashboard(
        hass, entry, marker, dashboards, recovering=recovering
    )
    if url_path is not None:
        await _async_sync_all_metadata(hass, dashboards)
    return url_path


async def async_ensure_dashboard(hass, entry) -> str | None:
    """Reconcile an owned dashboard and return only a verified registered URL."""
    async with _dashboard_lock(hass):
        try:
            return await _async_ensure_dashboard(hass, entry)
        except (HomeAssistantError, OSError, ValueError):
            _LOGGER.exception("Could not reconcile the SV dashboard for %s", entry.title)
            return None
