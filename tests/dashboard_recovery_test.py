"""Behavioral regression tests for generated dashboard registration/recovery.

The production dashboard module, constants and capability module are loaded
unchanged. The small HA doubles model the contracts involved in this bug:
one native catalog with listeners, per-instance delayed catalog writes, and
separate persisted dashboard payloads. These are offline tests, not a claim
of Home Assistant runtime acceptance.

Boundary contracts were checked against Home Assistant Core 2026.5.0 and
2026.12.2: components/lovelace/{dashboard,__init__,const}.py and
helpers/collection.py in https://github.com/home-assistant/core.
"""

from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass, field
import importlib.util
from pathlib import Path
import re
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "custom_components/sv_dashboard"
LOVELACE_DATA = "lovelace"
PANELS = "frontend_panels"
UNLOADED = object()


class HomeAssistantError(Exception):
    """The tested boundary only needs HA's exception relationship."""


class ConfigNotFound(HomeAssistantError):
    """A catalog item can exist before its dashboard payload exists."""


def slugify(value, separator="_"):
    return re.sub(r"[^a-z0-9]+", separator, str(value).lower()).strip(separator)


@dataclass
class Entry:
    entry_id: str
    title: str
    data: dict = field(default_factory=dict)
    options: dict = field(default_factory=dict)


class Store:
    """Independent store instances, backed by an explicit persisted map."""

    def __class_getitem__(cls, _value):
        return cls

    def __init__(self, hass, version, key, **_kwargs):
        self.hass = hass
        self.key = key

    async def async_load(self):
        await asyncio.sleep(0)
        return deepcopy(self.hass.stores.get(self.key))

    async def async_save(self, data):
        hook = self.hass.store_save_hooks.pop(self.key, None)
        if hook is not None:
            await hook()
        self.hass.stores[self.key] = deepcopy(data)

    async def async_remove(self):
        self.hass.stores.pop(self.key, None)


@dataclass
class Panel:
    component_name: str
    frontend_url_path: str
    require_admin: bool = False
    show_in_sidebar: bool = True
    sidebar_title: str | None = None
    sidebar_icon: str | None = None
    config: dict = field(default_factory=dict)


def register_panel(hass, component_name, **kwargs):
    path = kwargs["frontend_url_path"]
    update = kwargs.pop("update", False)
    if path in hass.panels and not update:
        raise ValueError("Panel already registered")
    hass.panels[path] = Panel(component_name, **kwargs)


class LovelaceStorage:
    """Dashboard payload storage is independent of the dashboard catalog."""

    def __init__(self, hass, config):
        self.hass = hass
        self.config = deepcopy(config)
        self.url_path = self.config["url_path"]
        self.mode = "storage"
        self._key = f"lovelace.{self.config['id']}"
        self._config_cache = UNLOADED

    async def async_load(self, force=False):
        await asyncio.sleep(0)
        if self.hass.config.recovery_mode:
            raise ConfigNotFound
        if self._config_cache is UNLOADED:
            self.hass.payload_reads.append(self._key)
            if self._key in self.hass.payload_errors:
                raise self.hass.payload_errors[self._key]
            hook = self.hass.payload_read_hooks.pop(self._key, None)
            if hook is not None:
                await hook()
            self._config_cache = deepcopy(self.hass.payloads.get(self._key))
        if self._config_cache is None:
            raise ConfigNotFound(self.url_path)
        return deepcopy(self._config_cache)

    async def async_save(self, config):
        if self.hass.config.recovery_mode:
            raise HomeAssistantError("Saving not supported in recovery mode")
        # Core keeps a new config in memory before awaiting the storage write.
        self._config_cache = deepcopy(config)
        if self._key in self.hass.payload_save_errors:
            raise self.hass.payload_save_errors[self._key]
        self.hass.payloads[self._key] = deepcopy(config)
        self.hass.payload_saves.append((self._key, deepcopy(config)))


class IDManager:
    """The native catalog chooses a slug and a suffix for occupied IDs."""

    def __init__(self, data):
        self.data = data

    def generate_id(self, suggestion):
        base = slugify(suggestion)
        candidate = base
        suffix = 2
        while candidate in self.data:
            candidate = f"{base}_{suffix}"
            suffix += 1
        return candidate


class DashboardsCollection:
    """A native collection is long-lived; a new instance is a stale reader.

    Changes schedule a whole-catalog write. Nothing flushes merely because a
    different collection calls async_load. This distinction reproduces the
    lost-update failure even when two SV setup calls run consecutively.
    """

    def __init__(self, hass):
        self.hass = hass
        self.data = {}
        self.id_manager = IDManager(self.data)
        self.native = False
        self.hass.collections.append(self)

    async def async_load(self):
        await asyncio.sleep(0)
        for item in self.hass.disk_catalog:
            self.data[item["id"]] = deepcopy(item)
            if self.native:
                self.hass.register_catalog_item(item)

    def async_items(self):
        return list(self.data.values())

    def _schedule_save(self):
        # A Store owns its pending write: another instance has another writer.
        self.hass.pending_catalog_writes[id(self)] = self

    async def async_create_item(self, info):
        await asyncio.sleep(0)
        if info["url_path"] in self.hass.panels:
            raise HomeAssistantError("Dashboard URL already registered")
        item = {
            "show_in_sidebar": True,
            "require_admin": False,
            "mode": "storage",
            **deepcopy(info),
        }
        item["id"] = self.id_manager.generate_id(item["url_path"])
        self.data[item["id"]] = item
        self._schedule_save()
        self.hass.catalog_creates.append(deepcopy(item))
        if self.native:
            self.hass.register_catalog_item(item)
        return deepcopy(item)

    async def async_update_item(self, item_id, updates):
        await asyncio.sleep(0)
        if item_id not in self.data:
            raise HomeAssistantError("Dashboard ID missing")
        self.data[item_id] = {**self.data[item_id], **deepcopy(updates)}
        self._schedule_save()
        self.hass.catalog_updates.append((item_id, deepcopy(updates)))
        if self.native:
            self.hass.register_catalog_item(self.data[item_id], update=True)
        return deepcopy(self.data[item_id])


class DashboardsCollectionWebSocket:
    def __init__(self, collection):
        self.storage_collection = collection

    def ws_list_item(self, *_args):
        raise AssertionError("No websocket handler should be called by SV")


class Hass:
    """Persisted data and runtime registrations are deliberately separate."""

    def __init__(self, entries):
        self.entries = entries
        self.stores = {}
        self.store_save_hooks = {}
        self.payloads = {}
        self.payload_errors = {}
        self.payload_save_errors = {}
        self.payload_reads = []
        self.payload_read_hooks = {}
        self.disk_catalog = []
        self.collections = []
        self.pending_catalog_writes = {}
        self.catalog_creates = []
        self.catalog_updates = []
        self.payload_saves = []
        self.config = SimpleNamespace(recovery_mode=False)
        self.data = {
            LOVELACE_DATA: SimpleNamespace(dashboards={}),
            PANELS: {},
            "sv_dashboard": {
                entry.entry_id: SimpleNamespace(data={"powertrain": "electric"})
                for entry in entries
            },
        }
        self.config_entries = SimpleNamespace(async_entries=lambda _domain: list(entries))
        self.devices = {
            entry.data["vehicle_device_id"]: SimpleNamespace(manufacturer="MyPeugeot")
            for entry in entries
        }
        self.catalog = DashboardsCollection(self)
        self.catalog.native = True
        handler = DashboardsCollectionWebSocket(self.catalog)
        self.data["websocket_api"] = {"lovelace/dashboards/list": (handler.ws_list_item, None)}

    @property
    def dashboards(self):
        return self.data[LOVELACE_DATA].dashboards

    @property
    def panels(self):
        return self.data[PANELS]

    def register_catalog_item(self, item, *, update=False):
        path = item["url_path"]
        if update:
            # Core's update listener expects the runtime object to exist.
            self.dashboards[path].config = deepcopy(item)
        else:
            if path in self.dashboards:
                return
            self.dashboards[path] = LovelaceStorage(self, item)
        try:
            register_panel(
                self,
                "lovelace",
                frontend_url_path=path,
                require_admin=item["require_admin"],
                show_in_sidebar=item["show_in_sidebar"],
                sidebar_title=item["title"],
                sidebar_icon=item.get("icon", "mdi:lovelace"),
                config={"mode": "storage"},
                update=update,
            )
        except ValueError:
            # Core logs conflicting panel registration after catalog creation.
            pass

    def seed_dashboard(self, path, config, **metadata):
        item = {
            "id": slugify(path),
            "url_path": path,
            "title": "Saved dashboard",
            "icon": "mdi:car-electric",
            "show_in_sidebar": True,
            "require_admin": False,
            "mode": "storage",
            **metadata,
        }
        self.catalog.data[item["id"]] = deepcopy(item)
        self.disk_catalog = deepcopy(self.catalog.async_items())
        self.payloads[f"lovelace.{item['id']}"] = deepcopy(config)
        self.register_catalog_item(item)
        return item

    def marker(self, entry, path=None, **extra):
        marker = {"handled": True, **extra}
        if path is not None:
            marker["url_path"] = path
        self.stores[f"sv_dashboard_{entry.entry_id}_dashboard"] = marker
        return marker

    def flush_catalog(self):
        for collection in self.pending_catalog_writes.values():
            self.disk_catalog = deepcopy(collection.async_items())
        self.pending_catalog_writes.clear()

    async def restart(self):
        self.flush_catalog()
        self.data[LOVELACE_DATA] = SimpleNamespace(dashboards={})
        self.data[PANELS] = {}
        self.catalog = DashboardsCollection(self)
        self.catalog.native = True
        await self.catalog.async_load()
        handler = DashboardsCollectionWebSocket(self.catalog)
        self.data["websocket_api"] = {"lovelace/dashboards/list": (handler.ws_list_item, None)}


def load_production_dashboard():
    """Import actual SV modules while substituting only their HA boundary."""
    def module(name, **attributes):
        value = ModuleType(name)
        value.__dict__.update(attributes)
        value.__path__ = []
        return value

    ha = module("homeassistant")
    components = module("homeassistant.components")
    frontend = module(
        "homeassistant.components.frontend",
        DATA_PANELS=PANELS,
        Panel=Panel,
        async_panel_exists=lambda hass, path: path in hass.panels,
        async_register_built_in_panel=register_panel,
    )
    websocket = module("homeassistant.components.websocket_api", DOMAIN="websocket_api")
    lovelace = module("homeassistant.components.lovelace")
    lovelace_dashboard = module(
        "homeassistant.components.lovelace.dashboard",
        DashboardsCollection=DashboardsCollection,
        DashboardsCollectionWebSocket=DashboardsCollectionWebSocket,
        LovelaceStorage=LovelaceStorage,
    )
    lovelace_const = module(
        "homeassistant.components.lovelace.const",
        LOVELACE_DATA=LOVELACE_DATA,
        MODE_STORAGE="storage",
        ConfigNotFound=ConfigNotFound,
    )
    helpers = module("homeassistant.helpers")
    registry = module(
        "homeassistant.helpers.device_registry",
        async_get=lambda hass: SimpleNamespace(async_get=lambda key: hass.devices.get(key)),
    )
    modules = {
        "homeassistant": ha,
        "homeassistant.components": components,
        frontend.__name__: frontend,
        websocket.__name__: websocket,
        lovelace.__name__: lovelace,
        lovelace_dashboard.__name__: lovelace_dashboard,
        lovelace_const.__name__: lovelace_const,
        "homeassistant.exceptions": module(
            "homeassistant.exceptions", HomeAssistantError=HomeAssistantError
        ),
        helpers.__name__: helpers,
        registry.__name__: registry,
        "homeassistant.helpers.storage": module("homeassistant.helpers.storage", Store=Store),
        "homeassistant.util": module("homeassistant.util", slugify=slugify),
        "homeassistant.core": module("homeassistant.core", HomeAssistant=Hass),
        "homeassistant.const": module(
            "homeassistant.const",
            Platform=SimpleNamespace(
                SENSOR="sensor", SWITCH="switch", BUTTON="button", NUMBER="number",
                SELECT="select", TIME="time",
            ),
        ),
    }
    package_name = "_sv_dashboard_recovery_package"
    package = module(package_name)
    package.__path__ = [str(PACKAGE)]
    modules[package_name] = package
    with patch.dict(sys.modules, modules):
        for name in ("const", "capabilities", "dashboard"):
            qualified = f"{package_name}.{name}"
            spec = importlib.util.spec_from_file_location(qualified, PACKAGE / f"{name}.py")
            loaded = importlib.util.module_from_spec(spec)
            sys.modules[qualified] = loaded
            spec.loader.exec_module(loaded)
        return loaded


class DashboardRecoveryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.module = load_production_dashboard()
        self.phev = Entry("entry-a", "PHEV", {"vehicle_device_id": "device-a"})
        self.ev = Entry("entry-b", "EV", {"vehicle_device_id": "device-b"})
        self.hass = Hass([self.phev, self.ev])

    def strategy(self, entry):
        return {"strategy": {"type": self.module.AUTO_DASHBOARD_STRATEGY, "entry_id": entry.entry_id}}

    def catalog_paths(self):
        return {item["url_path"] for item in self.hass.catalog.async_items()}

    async def test_missing_second_dashboard_restored_at_its_saved_path(self):
        first = self.hass.seed_dashboard("peugeot-dashboard", self.strategy(self.phev))
        self.hass.marker(self.phev, "peugeot-dashboard")
        self.hass.marker(self.ev, "peugeot-dashboard-2")
        before = deepcopy(self.hass.payloads[f"lovelace.{first['id']}"])

        path = await self.module.async_ensure_dashboard(self.hass, self.ev)

        self.assertEqual(path, "peugeot-dashboard-2")
        self.assertEqual(self.catalog_paths(), {"peugeot-dashboard", "peugeot-dashboard-2"})
        self.assertIn(path, self.hass.panels)
        self.assertEqual(await self.hass.dashboards[path].async_load(False), self.strategy(self.ev))
        self.assertEqual(self.hass.payloads[f"lovelace.{first['id']}"], before)
        await self.hass.restart()
        self.assertEqual(set(self.hass.dashboards), {"peugeot-dashboard", "peugeot-dashboard-2"})

    async def test_sequential_setup_survives_delayed_catalog_flush_and_restart(self):
        self.hass.seed_dashboard("house-energy", {"views": [{"title": "Energy"}]})
        first = await self.module.async_ensure_dashboard(self.hass, self.phev)
        second = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertEqual({first, second}, {"peugeot-dashboard", "peugeot-dashboard-2"})
        await self.hass.restart()
        self.assertEqual(set(self.hass.dashboards), {"house-energy", first, second})
        self.assertEqual(await self.hass.dashboards[first].async_load(False), self.strategy(self.phev))
        self.assertEqual(await self.hass.dashboards[second].async_load(False), self.strategy(self.ev))
        self.assertFalse(self.hass.panels[first].require_admin)
        self.assertFalse(self.hass.panels[second].require_admin)

    async def test_concurrent_same_brand_setup_has_distinct_persistent_dashboards(self):
        paths = await asyncio.gather(
            self.module.async_ensure_dashboard(self.hass, self.phev),
            self.module.async_ensure_dashboard(self.hass, self.ev),
        )
        self.assertEqual(set(paths), {"peugeot-dashboard", "peugeot-dashboard-2"})
        await self.hass.restart()
        for entry, path in zip((self.phev, self.ev), paths):
            self.assertIn(path, self.hass.panels)
            self.assertEqual(await self.hass.dashboards[path].async_load(False), self.strategy(entry))

    async def test_core_ui_update_after_sv_create_keeps_both_catalog_items(self):
        energy = self.hass.seed_dashboard("house-energy", {"views": []})
        car_path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        await self.hass.catalog.async_update_item(energy["id"], {"title": "Energy renamed in HA"})
        await self.hass.restart()
        self.assertEqual(set(self.hass.dashboards), {"house-energy", car_path})
        self.assertEqual(self.hass.dashboards["house-energy"].config["title"], "Energy renamed in HA")

    async def test_orphan_dashboard_payload_with_user_edits_is_preserved(self):
        payload = {**self.strategy(self.ev), "views": [{"title": "My view", "cards": []}], "title": "Keep me"}
        self.hass.payloads["lovelace.peugeot_dashboard_2"] = deepcopy(payload)
        self.hass.marker(self.ev, "peugeot-dashboard-2")
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertEqual(path, "peugeot-dashboard-2")
        self.assertIn(path, self.hass.dashboards)
        self.assertEqual(await self.hass.dashboards[path].async_load(False), payload)
        self.assertEqual(self.hass.payload_saves, [])

    async def test_orphan_custom_views_are_preserved_without_inserting_strategy(self):
        payload = {"views": [{"title": "Taken over", "cards": []}]}
        self.hass.payloads["lovelace.peugeot_dashboard_2"] = deepcopy(payload)
        self.hass.marker(self.ev, "peugeot-dashboard-2")
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertEqual(path, "peugeot-dashboard-2")
        self.assertIn(path, self.hass.dashboards)
        self.assertEqual(await self.hass.dashboards[path].async_load(False), payload)
        self.assertEqual(self.hass.payload_saves, [])

    async def test_existing_custom_dashboard_is_not_renamed_or_rewritten(self):
        payload = {"views": [{"title": "My static view"}]}
        item = self.hass.seed_dashboard("peugeot-dashboard-2", payload, title="My title", icon="mdi:star")
        self.hass.marker(self.ev, "peugeot-dashboard-2")
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertEqual(path, item["url_path"])
        self.assertEqual(self.hass.catalog.data[item["id"]], item)
        self.assertEqual(self.hass.payload_saves, [])
        self.assertEqual(self.hass.catalog_updates, [])

    async def test_missing_panel_is_recreated_with_existing_visibility_restrictions(self):
        item = self.hass.seed_dashboard(
            "peugeot-dashboard-2", self.strategy(self.ev),
            title="Peugeot (2)", show_in_sidebar=False, require_admin=True,
        )
        self.hass.marker(self.ev, item["url_path"])
        del self.hass.panels[item["url_path"]]
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIn(path, self.hass.panels)
        panel = self.hass.panels[path]
        self.assertFalse(panel.show_in_sidebar)
        self.assertTrue(panel.require_admin)
        self.assertEqual(self.hass.catalog_creates, [])
        self.assertEqual(self.hass.payload_saves, [])

    async def test_existing_catalog_item_with_missing_runtime_map_is_rebound(self):
        item = self.hass.seed_dashboard(
            "peugeot-dashboard-2", self.strategy(self.ev),
            title="Peugeot (2)", show_in_sidebar=False, require_admin=True,
        )
        self.hass.marker(self.ev, item["url_path"])
        del self.hass.dashboards[item["url_path"]]
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertEqual(path, item["url_path"])
        self.assertIn(path, self.hass.dashboards)
        self.assertEqual(await self.hass.dashboards[path].async_load(False), self.strategy(self.ev))
        self.assertFalse(self.hass.panels[path].show_in_sidebar)
        self.assertTrue(self.hass.panels[path].require_admin)
        self.assertEqual(self.hass.catalog_creates, [])
        self.assertEqual(self.hass.payload_saves, [])

    async def test_legacy_recovery_without_visibility_snapshot_requires_admin(self):
        self.hass.marker(self.ev, "peugeot-dashboard-2")
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertEqual(path, "peugeot-dashboard-2")
        self.assertIn(path, self.hass.panels)
        self.assertTrue(self.hass.panels[path].require_admin)

    async def test_recovery_retains_saved_metadata_visibility_flags(self):
        self.hass.marker(
            self.ev, "peugeot-dashboard-2", dashboard_id="peugeot_dashboard_2",
            metadata={
                "title": "Peugeot (2)", "icon": "mdi:car-electric",
                "show_in_sidebar": False, "require_admin": False,
            },
        )
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertEqual(path, "peugeot-dashboard-2")
        self.assertIn(path, self.hass.panels)
        self.assertFalse(self.hass.panels[path].show_in_sidebar)
        self.assertFalse(self.hass.panels[path].require_admin)

    async def test_recovery_mode_does_not_modify_catalog_payload_or_marker(self):
        self.hass.config.recovery_mode = True
        self.hass.marker(self.ev, "peugeot-dashboard-2")
        stores_before = deepcopy(self.hass.stores)
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIsNone(path)
        self.assertEqual(self.catalog_paths(), set())
        self.assertEqual(self.hass.payload_saves, [])
        self.assertEqual(self.hass.stores, stores_before)
        self.assertEqual(self.hass.pending_catalog_writes, {})

    async def test_unsafe_saved_path_is_rejected_before_any_payload_probe(self):
        self.hass.marker(self.ev, "../outside")
        stores_before = deepcopy(self.hass.stores)
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIsNone(path)
        self.assertEqual(self.hass.payload_reads, [])
        self.assertEqual(self.hass.payload_saves, [])
        self.assertEqual(self.catalog_paths(), set())
        self.assertEqual(self.hass.stores, stores_before)

    async def test_unreadable_orphan_payload_is_not_treated_as_missing(self):
        self.hass.marker(self.ev, "peugeot-dashboard-2")
        self.hass.payload_errors["lovelace.peugeot_dashboard_2"] = HomeAssistantError("Cannot read dashboard")
        stores_before = deepcopy(self.hass.stores)
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIsNone(path)
        self.assertEqual(self.hass.payload_saves, [])
        self.assertEqual(self.catalog_paths(), set())
        self.assertEqual(self.hass.panels, {})
        self.assertEqual(self.hass.stores, stores_before)

    async def test_owned_legacy_strategy_migration_preserves_user_fields(self):
        payload = {
            "strategy": {
                "type": self.module.LEGACY_AUTO_DASHBOARD_STRATEGY,
                "entry_id": self.ev.entry_id,
                "user_option": "keep",
            },
            "views": [{"title": "User view", "cards": []}],
            "title": "User payload title",
        }
        item = self.hass.seed_dashboard("peugeot-dashboard-2", payload)
        self.hass.marker(self.ev, item["url_path"])
        expected = deepcopy(payload)
        expected["strategy"]["type"] = self.module.AUTO_DASHBOARD_STRATEGY
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertEqual(path, item["url_path"])
        self.assertEqual(self.hass.payloads[f"lovelace.{item['id']}"], expected)
        self.assertEqual(self.hass.catalog_creates, [])
        self.assertEqual(len(self.hass.payload_saves), 1)

    async def test_native_user_edit_during_marker_save_is_not_overwritten_by_legacy_migration(self):
        legacy = {
            "strategy": {
                "type": self.module.LEGACY_AUTO_DASHBOARD_STRATEGY,
                "entry_id": self.ev.entry_id,
            }
        }
        item = self.hass.seed_dashboard("peugeot-dashboard-2", legacy, title="Personal dashboard")
        self.hass.marker(self.ev, item["url_path"])
        user_payload = {"views": [{"title": "Saved in native editor", "cards": []}]}

        async def edit_from_native_ui():
            await self.hass.dashboards[item["url_path"]].async_save(user_payload)

        marker_key = f"sv_dashboard_{self.ev.entry_id}_dashboard"
        self.hass.store_save_hooks[marker_key] = edit_from_native_ui
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)

        self.assertEqual(path, item["url_path"])
        self.assertEqual(self.hass.store_save_hooks, {})
        self.assertEqual(self.hass.payloads[f"lovelace.{item['id']}"], user_payload)
        self.assertEqual(self.hass.payload_saves, [(f"lovelace.{item['id']}", user_payload)])
        self.assertEqual(self.hass.catalog.data[item["id"]], item)
        self.assertEqual(self.hass.catalog_updates, [])

    async def test_native_panel_claim_during_payload_read_prevents_metadata_overwrite(self):
        self.ev.options["dashboard_name"] = "Requested SV title"
        item = self.hass.seed_dashboard("peugeot-dashboard-2", self.strategy(self.ev), title="Previous")
        self.hass.marker(self.ev, item["url_path"])
        markers_before = deepcopy(self.hass.stores)
        payloads_before = deepcopy(self.hass.payloads)

        async def claim_panel_from_other_integration():
            register_panel(
                self.hass,
                "custom-other",
                frontend_url_path=item["url_path"],
                sidebar_title="Other integration",
                require_admin=True,
                update=True,
            )

        self.hass.payload_read_hooks[f"lovelace.{item['id']}"] = claim_panel_from_other_integration
        await self.module.async_sync_generated_dashboard_metadata(self.hass)

        self.assertEqual(self.hass.payload_read_hooks, {})
        panel = self.hass.panels[item["url_path"]]
        self.assertEqual(panel.component_name, "custom-other")
        self.assertEqual(panel.sidebar_title, "Other integration")
        self.assertTrue(panel.require_admin)
        self.assertEqual(self.hass.catalog.data[item["id"]], item)
        self.assertEqual(self.hass.catalog_updates, [])
        self.assertEqual(self.hass.payloads, payloads_before)
        self.assertEqual(self.hass.stores, markers_before)

    async def test_payload_save_failure_retries_after_restart_without_duplicate_dashboard(self):
        key = "lovelace.peugeot_dashboard"
        self.hass.payload_save_errors[key] = HomeAssistantError("Simulated save failure")
        self.assertIsNone(await self.module.async_ensure_dashboard(self.hass, self.ev))
        self.assertNotIn(key, self.hass.payloads)
        self.assertEqual(self.catalog_paths(), {"peugeot-dashboard"})
        self.assertEqual(len(self.hass.catalog_creates), 1)
        marker_key = f"sv_dashboard_{self.ev.entry_id}_dashboard"
        self.assertEqual(self.hass.stores[marker_key]["url_path"], "peugeot-dashboard")
        self.assertEqual(self.hass.stores[marker_key]["dashboard_id"], "peugeot_dashboard")

        # A fresh HA runtime must reconstruct the missing payload from the
        # retained catalog/marker, without trusting the failed save's cache.
        await self.hass.restart()
        del self.hass.payload_save_errors[key]
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertEqual(path, "peugeot-dashboard")
        self.assertEqual(self.catalog_paths(), {path})
        self.assertEqual(len(self.hass.catalog_creates), 1)
        self.assertEqual(self.hass.payloads[key], self.strategy(self.ev))

    async def test_fresh_setup_skips_storage_id_owned_by_different_url(self):
        payload = {"views": [{"title": "Unrelated"}]}
        item = self.hass.seed_dashboard("user-custom", payload, id="peugeot_dashboard")
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertEqual(path, "peugeot-dashboard-2")
        self.assertEqual(self.hass.catalog.data[item["id"]], item)
        self.assertEqual(self.hass.payloads["lovelace.peugeot_dashboard"], payload)
        await self.hass.restart()
        self.assertEqual(set(self.hass.dashboards), {"user-custom", path})
        self.assertEqual(await self.hass.dashboards[path].async_load(False), self.strategy(self.ev))

    async def test_recovery_with_occupied_storage_id_does_not_choose_new_identity(self):
        payload = {"views": [{"title": "Unrelated"}]}
        item = self.hass.seed_dashboard("user-custom", payload, id="peugeot_dashboard_2")
        self.hass.marker(self.ev, "peugeot-dashboard-2")
        stores_before = deepcopy(self.hass.stores)
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIsNone(path)
        self.assertEqual(self.hass.catalog.data, {item["id"]: item})
        self.assertEqual(self.hass.stores, stores_before)
        self.assertEqual(self.hass.payloads, {"lovelace.peugeot_dashboard_2": payload})
        self.assertEqual(self.hass.catalog_creates, [])
        self.assertEqual(self.hass.payload_saves, [])

    async def test_metadata_updates_share_native_catalog_and_preserve_flags(self):
        self.phev.options["dashboard_name"] = "First renamed"
        self.ev.options["dashboard_name"] = "Second renamed"
        first = self.hass.seed_dashboard(
            "peugeot-dashboard", self.strategy(self.phev), show_in_sidebar=False, require_admin=True
        )
        second = self.hass.seed_dashboard("peugeot-dashboard-2", self.strategy(self.ev))
        self.hass.seed_dashboard("house-energy", {"views": []}, title="Unrelated")
        self.hass.marker(self.phev, first["url_path"])
        self.hass.marker(self.ev, second["url_path"])
        payloads_before = deepcopy(self.hass.payloads)
        await self.module.async_sync_generated_dashboard_metadata(self.hass)
        await self.hass.restart()
        self.assertEqual(self.hass.dashboards[first["url_path"]].config["title"], "First renamed")
        self.assertEqual(self.hass.dashboards[second["url_path"]].config["title"], "Second renamed")
        self.assertFalse(self.hass.panels[first["url_path"]].show_in_sidebar)
        self.assertTrue(self.hass.panels[first["url_path"]].require_admin)
        self.assertEqual(self.hass.dashboards["house-energy"].config["title"], "Unrelated")
        self.assertEqual(self.hass.payloads, payloads_before)

    async def test_matching_user_managed_strategy_is_reused_without_metadata_changes(self):
        payload = {**self.strategy(self.ev), "views": [{"title": "Extras"}]}
        item = self.hass.seed_dashboard(
            "family-car", payload, title="Family", icon="mdi:star", show_in_sidebar=False, require_admin=True
        )
        before = deepcopy(self.hass.payloads)
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertEqual(path, "family-car")
        self.assertEqual(self.hass.catalog.data[item["id"]], item)
        self.assertEqual(self.hass.payloads, before)
        self.assertEqual(self.hass.catalog_updates, [])

    async def test_removed_user_managed_strategy_is_not_recreated_as_owned(self):
        self.hass.marker(self.ev, reason="existing_strategy", navigation_url_path="family-car")
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIsNone(path)
        self.assertEqual(self.catalog_paths(), set())
        self.assertEqual(self.hass.payloads, {})

    async def test_foreign_entry_at_saved_path_is_left_untouched(self):
        item = self.hass.seed_dashboard("peugeot-dashboard-2", self.strategy(self.phev), title="Other car")
        self.hass.marker(self.ev, item["url_path"])
        before = deepcopy(self.hass.payloads)
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIsNone(path)
        self.assertEqual(self.hass.catalog.data[item["id"]], item)
        self.assertEqual(self.hass.payloads, before)
        self.assertEqual(self.hass.catalog_creates, [])
        self.assertEqual(self.hass.catalog_updates, [])

    async def test_foreign_panel_without_lovelace_catalog_is_not_replaced(self):
        self.hass.marker(self.ev, "peugeot-dashboard-2")
        register_panel(self.hass, "custom-other", frontend_url_path="peugeot-dashboard-2", sidebar_title="Other")
        before = deepcopy(self.hass.panels)
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIsNone(path)
        self.assertEqual(self.hass.panels, before)
        self.assertEqual(self.catalog_paths(), set())
        self.assertEqual(self.hass.payloads, {})

    async def test_foreign_strategy_at_saved_path_is_left_untouched(self):
        payload = {"strategy": {"type": "custom:other-dashboard"}}
        item = self.hass.seed_dashboard("peugeot-dashboard-2", payload, title="Other dashboard")
        self.hass.marker(self.ev, item["url_path"])
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIsNone(path)
        self.assertEqual(self.hass.catalog.data[item["id"]], item)
        self.assertEqual(await self.hass.dashboards[item["url_path"]].async_load(False), payload)
        self.assertEqual(self.hass.catalog_updates, [])
        self.assertEqual(self.hass.payload_saves, [])

    async def test_foreign_orphan_payload_is_not_republished_for_wrong_vehicle(self):
        payload = self.strategy(self.phev)
        self.hass.payloads["lovelace.peugeot_dashboard_2"] = deepcopy(payload)
        self.hass.marker(self.ev, "peugeot-dashboard-2")
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIsNone(path)
        self.assertEqual(self.catalog_paths(), set())
        self.assertEqual(self.hass.panels, {})
        self.assertEqual(self.hass.payloads, {"lovelace.peugeot_dashboard_2": payload})
        self.assertEqual(self.hass.payload_saves, [])

    async def test_missing_native_catalog_adapter_does_not_create_private_writer(self):
        self.hass.data["websocket_api"] = {}
        before = len(self.hass.collections)
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIsNone(path)
        self.assertEqual(len(self.hass.collections), before)
        self.assertEqual(self.catalog_paths(), set())
        self.assertEqual(self.hass.payloads, {})

    async def test_wrong_handler_owner_does_not_create_private_writer(self):
        class WrongOwner:
            storage_collection = self.hass.catalog

            def ws_list_item(self, *_args):
                raise AssertionError("Handler must not be executed")

        self.hass.data["websocket_api"]["lovelace/dashboards/list"] = (WrongOwner().ws_list_item, None)
        before = len(self.hass.collections)
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIsNone(path)
        self.assertEqual(len(self.hass.collections), before)
        self.assertEqual(self.hass.payloads, {})

    async def test_wrong_collection_type_does_not_create_private_writer(self):
        owner = DashboardsCollectionWebSocket(SimpleNamespace(data={}))
        self.hass.data["websocket_api"]["lovelace/dashboards/list"] = (owner.ws_list_item, None)
        before = len(self.hass.collections)
        path = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertIsNone(path)
        self.assertEqual(len(self.hass.collections), before)
        self.assertEqual(self.catalog_paths(), set())
        self.assertEqual(self.hass.payloads, {})

    async def test_metadata_sync_without_native_adapter_has_no_private_writer_fallback(self):
        item = self.hass.seed_dashboard("peugeot-dashboard-2", self.strategy(self.ev), title="Keep")
        self.hass.marker(self.ev, item["url_path"])
        self.hass.data["websocket_api"] = {}
        before = len(self.hass.collections)
        await self.module.async_sync_generated_dashboard_metadata(self.hass)
        self.assertEqual(len(self.hass.collections), before)
        self.assertEqual(self.hass.catalog.data[item["id"]], item)
        self.assertEqual(self.hass.catalog_updates, [])
        self.assertEqual(self.hass.pending_catalog_writes, {})

    async def test_repeated_ensure_is_idempotent(self):
        first = await self.module.async_ensure_dashboard(self.hass, self.ev)
        before_catalog = deepcopy(self.hass.catalog.async_items())
        before_payload = deepcopy(self.hass.payloads)
        before_creates = len(self.hass.catalog_creates)
        again = await self.module.async_ensure_dashboard(self.hass, self.ev)
        self.assertEqual(again, first)
        self.assertEqual(self.hass.catalog.async_items(), before_catalog)
        self.assertEqual(self.hass.payloads, before_payload)
        self.assertEqual(len(self.hass.catalog_creates), before_creates)


if __name__ == "__main__":
    unittest.main()
