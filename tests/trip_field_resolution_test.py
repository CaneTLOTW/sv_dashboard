"""Canonical trip field-resolution and rebuild regression tests."""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime
import importlib.util
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).parents[1]
PACKAGE_PATH = ROOT / "custom_components" / "sv_dashboard"
FIXTURE = json.loads((ROOT / "tests/fixtures/trip-field-resolution.json").read_text())


def _install_stubs():
    ha = types.ModuleType("homeassistant")
    ha.__path__ = []
    components = types.ModuleType("homeassistant.components")
    components.__path__ = []
    recorder = types.ModuleType("homeassistant.components.recorder")
    recorder.history = types.ModuleType("homeassistant.components.recorder.history")
    recorder.get_instance = lambda _hass: None
    components.recorder = recorder
    helpers = types.ModuleType("homeassistant.helpers")
    helpers.__path__ = []
    storage = types.ModuleType("homeassistant.helpers.storage")
    storage.Store = object
    core = types.ModuleType("homeassistant.core")
    core.callback = lambda function: function
    util = types.ModuleType("homeassistant.util")
    util.__path__ = []
    dt = types.ModuleType("homeassistant.util.dt")
    dt.utcnow = lambda: datetime(2026, 10, 2, 12, tzinfo=UTC)
    dt.as_utc = lambda value: value.astimezone(UTC)

    def parse_datetime(value):
        text = str(value)
        return datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)

    dt.parse_datetime = parse_datetime
    util.dt = dt
    sys.modules.update(
        {
            "homeassistant": ha,
            "homeassistant.components": components,
            "homeassistant.components.recorder": recorder,
            "homeassistant.components.recorder.history": recorder.history,
            "homeassistant.helpers": helpers,
            "homeassistant.helpers.storage": storage,
            "homeassistant.core": core,
            "homeassistant.util": util,
            "homeassistant.util.dt": dt,
        }
    )

    package = types.ModuleType("sv_dashboard")
    package.__path__ = [str(PACKAGE_PATH)]
    sys.modules["sv_dashboard"] = package

    const = types.ModuleType("sv_dashboard.const")
    const.CONF_VEHICLE_SLUG = "vehicle_slug"
    const.DEFAULT_OPTIONS = {"history_hours": 2160}
    const.DOMAIN = "sv_dashboard"
    const.OPTION_HISTORY_HOURS = "history_hours"
    const.UPSTREAM_DOMAIN = "stellantis_vehicles"

    def stub(name, **attributes):
        module = types.ModuleType(f"sv_dashboard.{name}")
        for key, value in attributes.items():
            setattr(module, key, value)
        sys.modules[module.__name__] = module

    stub("const", **{key: getattr(const, key) for key in dir(const) if key.isupper()})
    stub("charge_policy", allow_soc_only_charge_reconstruction=lambda *_args: False)
    stub("entity_identity", vehicle_vin=lambda *_args: None)
    class TransportUnavailable(Exception):
        pass

    stub(
        "server_history_transport",
        HistoricalTripsTransportUnavailable=TransportUnavailable,
        async_fetch_historical_trips=lambda *_args, **_kwargs: None,
        historical_transport_available=lambda *_args: False,
        historical_transport_retryable=lambda *_args: False,
        server_history_retry_allowed=lambda *_args: False,
    )
    stub(
        "upstream_compat",
        freshest_upstream_timestamp=lambda *_args: None,
        get_upstream_coordinator_data=lambda *_args: None,
        resolve_loaded_upstream=lambda *_args: None,
    )


_install_stubs()
SPEC = importlib.util.spec_from_file_location(
    "sv_dashboard.server_history", PACKAGE_PATH / "server_history.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def _scenario():
    item = deepcopy(FIXTURE["duplicated_boundary"])
    return item["server"], item["local"]


def _set_pair(raw, section, energy_type, field, values):
    entries = raw[section]
    target = next(item for item in entries if item["type"] == energy_type)
    target[field] = values[0]
    other = next(item for item in raw["endEnergies"] if item["type"] == energy_type)
    other[field] = values[1]


def _set_local_pair(local, evidence_field, legacy_start, legacy_end, values):
    local[legacy_start], local[legacy_end] = values
    for edge, value in zip(("start", "end"), values):
        observation = local.get("boundary_evidence", {}).get(edge, {}).get(evidence_field)
        if isinstance(observation, dict):
            observation["value"] = value


def _rebuild(raw, local=None, capacity=40, capacity_source="fixture_capacity"):
    manager = object.__new__(MODULE.ServerHistoryManager)
    manager.data = {
        "server_trips_raw": [deepcopy(raw)],
        "recorder_observed_charges_archive": [],
        "recorder_observed_charges": [],
        "recorder_capacity_samples_archive": [],
        "recorder_capacity_samples": [],
        "legacy_live_snapshot": None,
    }
    manager.metrics = types.SimpleNamespace(data={"trips": [deepcopy(local)] if local else [], "charges": []})
    manager._capacity_for_trip = lambda _raw: (capacity, capacity_source) if capacity else (None, None)
    manager._hydrate_observed_sessions = lambda rows: rows
    manager._annotate_legacy_trip_matches = lambda _trips: None
    manager._update_archive_metadata = lambda: None
    manager._rebuild_canonical()
    return manager.data["canonical_trips"][0]


def test_duplicate_server_boundary_uses_matched_local_values_and_keeps_raw_truth():
    raw, local = _scenario()
    raw_before = deepcopy(raw)
    result = _rebuild(raw, local)

    assert (result["soc_start"], result["soc_end"]) == (70, 67)
    assert (result["electric_range_start_km"], result["electric_range_end_km"]) == (50, 44)
    assert result["field_sources"]["soc_start"] == "sv_local_trip_boundary"
    assert result["field_conflicts"]["soc_start"] == {
        "server": 67,
        "local": 70,
        "resolution": "matched_local_boundary",
    }
    assert result["field_sources"]["electric_range_start_km"] == "sv_local_trip_boundary"
    assert result["field_sources"]["fuel_level_start"] == "stellantis_trip.startEnergies.Fuel.level"
    assert result["raw_server"] == raw_before
    assert result["energy_kwh"] == 1.0
    assert result["energy_estimated"] is True
    assert result["energy_source"] == "sv_local_trip_residual_energy_delta"
    assert result["local_evidence_match"]["matched"] is True


def test_legitimate_equal_soc_stays_equal_and_does_not_invent_energy():
    raw, local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [70, 70])
    _set_local_pair(local, "soc", "start_soc", "end_soc", [70, 70])
    for edge in ("start", "end"):
        local["boundary_evidence"][edge].pop("residual_energy_kwh", None)

    result = _rebuild(raw, local)

    assert (result["soc_start"], result["soc_end"]) == (70, 70)
    assert result["energy_kwh"] is None
    assert result["energy_estimated"] is False


def test_equal_local_soc_does_not_override_server_without_proven_boundary_change():
    raw, local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [67, 67])
    _set_local_pair(local, "soc", "start_soc", "end_soc", [70, 70])
    for edge in ("start", "end"):
        local["boundary_evidence"][edge].pop("residual_energy_kwh", None)

    result = _rebuild(raw, local)

    assert (result["soc_start"], result["soc_end"]) == (67, 67)
    assert result["field_sources"]["soc_start"] == "stellantis_trip.startEnergies.Electric.level"
    assert result["field_conflicts"]["soc_start"]["resolution"] == "ambiguous_server_retained"
    assert result["energy_kwh"] is None


def test_old_source_timestamp_is_only_fallback_not_proof_of_a_boundary_change():
    raw, local = _scenario()
    local["boundary_evidence"]["start"]["soc"]["source_time"] = "2026-10-01T10:02:00Z"
    local["boundary_evidence"]["start"]["residual_energy_kwh"]["source_time"] = "2026-10-01T10:02:00Z"

    result = _rebuild(raw, local)

    assert (result["soc_start"], result["soc_end"]) == (67, 67)
    assert result["field_conflicts"]["soc_start"]["resolution"] == "ambiguous_server_retained"
    assert result["energy_kwh"] is None


def test_capture_time_without_entity_timestamp_is_not_treated_as_source_time():
    raw, local = _scenario()
    for edge in ("start", "end"):
        local["boundary_evidence"][edge]["soc"]["timestamp_source"] = "received_at"
        local["boundary_evidence"][edge]["residual_energy_kwh"]["timestamp_source"] = "received_at"

    result = _rebuild(raw, local)

    assert (result["soc_start"], result["soc_end"]) == (67, 67)
    assert result["field_conflicts"]["soc_start"]["resolution"] == "ambiguous_server_retained"
    assert result["energy_kwh"] is None


def test_home_assistant_timestamp_is_fallback_not_strong_override_evidence():
    raw, local = _scenario()
    for edge in ("start", "end"):
        local["boundary_evidence"][edge]["soc"]["timestamp_source"] = "home_assistant"
        local["boundary_evidence"][edge]["residual_energy_kwh"]["timestamp_source"] = "home_assistant"

    result = _rebuild(raw, local)

    assert (result["soc_start"], result["soc_end"]) == (67, 67)
    assert result["field_conflicts"]["soc_start"]["resolution"] == "ambiguous_server_retained"
    assert result["energy_kwh"] is None


def test_exactness_is_measured_against_server_boundary_not_delayed_local_tracker():
    raw, local = _scenario()
    local["start_time"] = "2026-10-01T10:13:00Z"
    local["end_time"] = "2026-10-01T10:22:54Z"
    local["duration_seconds"] = 594
    local["boundary_evidence"]["start"]["soc"]["source_time"] = local["start_time"]
    local["boundary_evidence"]["end"]["soc"]["source_time"] = local["end_time"]
    local["boundary_evidence"]["start"]["residual_energy_kwh"]["source_time"] = local["start_time"]
    local["boundary_evidence"]["end"]["residual_energy_kwh"]["source_time"] = local["end_time"]

    result = _rebuild(raw, local)

    assert result["local_evidence_match"]["matched"] is True
    assert (result["soc_start"], result["soc_end"]) == (67, 67)
    assert result["field_conflicts"]["soc_start"]["resolution"] == "ambiguous_server_retained"
    assert result["energy_kwh"] is None


def test_valid_server_soc_delta_agreed_by_local_evidence_remains_server_sourced():
    raw, local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [80, 74])
    _set_local_pair(local, "soc", "start_soc", "end_soc", [80, 74])

    result = _rebuild(raw, local)

    assert (result["soc_start"], result["soc_end"]) == (80, 74)
    assert result["field_sources"]["soc_start"] == "stellantis_trip.startEnergies.Electric.level"
    assert "soc_start" not in result["field_conflicts"]


def test_impossible_server_soc_increase_yields_to_strong_local_boundary_evidence():
    raw, local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [0, 78])
    _set_local_pair(local, "soc", "start_soc", "end_soc", [72, 70])

    result = _rebuild(raw, local)

    assert (result["soc_start"], result["soc_end"]) == (72, 70)
    assert all(
        result["field_conflicts"][field]["resolution"] == "matched_local_boundary"
        for field in ("soc_start", "soc_end")
    )


def test_no_strong_match_preserves_server_duplicate_without_local_energy():
    raw, local = _scenario()
    local["start_time"] = "2026-09-30T10:09:18Z"

    result = _rebuild(raw, local, capacity=None)

    assert (result["soc_start"], result["soc_end"]) == (67, 67)
    assert result["energy_kwh"] is None
    assert result["local_evidence_match"] == {"matched": False, "reason": "no_strong_match"}
    assert result["field_sources"]["soc_start"] == "stellantis_trip.startEnergies.Electric.level"


def test_bad_local_composite_cannot_override_server_fields():
    raw, local = _scenario()
    bad = deepcopy(local)
    bad.update(
        {
            "distance_km": 25,
            "end_mileage": 2497.7,
            "duration_seconds": 362,
            "end_time": "2026-10-01T10:15:20Z",
        }
    )

    result = _rebuild(raw, bad, capacity=None)

    assert (result["soc_start"], result["soc_end"]) == (67, 67)
    assert result["local_evidence_match"]["matched"] is False


def test_electric_range_resolves_independently_from_soc_and_fuel():
    raw, local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [70, 67])

    result = _rebuild(raw, local)

    assert (result["soc_start"], result["soc_end"]) == (70, 67)
    assert result["field_sources"]["soc_start"].startswith("stellantis_trip.")
    assert result["electric_range_start_km"] == 50
    assert result["field_sources"]["electric_range_start_km"] == "sv_local_trip_boundary"
    assert (result["fuel_level_start"], result["fuel_level_end"]) == (100, 100)
    assert (result["fuel_range_start_km"], result["fuel_range_end_km"]) == (700, 700)


def test_direct_server_electric_energy_wins_over_local_estimates():
    raw, local = _scenario()
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 4500})

    result = _rebuild(raw, local)

    assert result["energy_kwh"] == 4.5
    assert result["energy_estimated"] is False
    assert result["energy_source"] == "stellantis_trip.energy_consumptions"


def test_direct_zero_electric_energy_keeps_canonical_rebuild_ready():
    """A valid direct 0 kWh measurement must not cause UnboundLocalError."""
    raw, local = _scenario()
    raw_before = deepcopy(raw)
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 0})
    result = _rebuild(raw, local)

    assert result["energy_kwh"] == 0
    assert result["energy_estimated"] is False
    assert result["energy_source"] == "stellantis_trip.energy_consumptions"
    # Strong local boundary evidence proves a SOC drop even when the direct
    # energy measurement legitimately reports zero.
    assert result["trip_type"] == "ev"
    assert result["raw_server"] == raw
    assert raw_before["energyConsumptions"] != raw["energyConsumptions"]


def test_direct_zero_electric_soc_drop_remains_ev_without_estimated_energy():
    raw, _local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [70, 67])
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 0})
    result = _rebuild(raw, None)

    assert (result["soc_start"], result["soc_end"]) == (70, 67)
    assert result["energy_kwh"] == 0
    assert result["energy_estimated"] is False
    assert result["trip_type"] == "ev"
    assert result["local_evidence_match"]["matched"] is False


def test_direct_zero_electric_with_fuel_and_soc_drop_keeps_hybrid_classification():
    raw, _local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [70, 67])
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 0})
    raw["energyConsumptions"][0].update({"consumption": 200, "avgConsumption": 400})
    result = _rebuild(raw, None)

    assert result["energy_kwh"] == 0
    assert result["fuel_consumption_l"] == 2
    assert result["energy_estimated"] is False
    assert result["trip_type"] == "hybrid"


def test_server_zero_is_overridden_only_by_correlated_persisted_soc_energy():
    raw, local = _scenario()
    before = deepcopy(raw)
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 0})
    local["energy_kwh"] = 1.2  # 70->67 % * 40 kWh from the local trip
    result = _rebuild(raw, local)

    assert result["local_evidence_match"]["matched"] is True
    assert result["energy_kwh"] == 1.2
    assert result["energy_per_100_km"] == 57.14
    assert result["energy_estimated"] is True
    assert result["energy_source"] == "sv_matched_local_soc_capacity_estimate"
    assert result["field_sources"]["energy_kwh"] == result["energy_source"]
    assert result["field_conflicts"]["energy_kwh"] == {
        "server": 0,
        "local": 1.2,
        "resolution": "corroborated_local_soc_estimate",
    }
    assert "server_zero_conflicts_with_local_soc_estimate" in result["quality_flags"]
    assert raw["energyConsumptions"][-1]["consumption"] == 0
    assert result["raw_server"] == raw
    assert before["energyConsumptions"] != raw["energyConsumptions"]


def test_positive_server_energy_stays_authoritative_even_with_local_soc_estimate():
    raw, local = _scenario()
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 900})
    local["energy_kwh"] = 1.2
    result = _rebuild(raw, local)
    assert result["energy_kwh"] == 0.9
    assert result["energy_estimated"] is False
    assert result["energy_source"] == "stellantis_trip.energy_consumptions"
    assert "energy_kwh" not in result["field_conflicts"]


def test_server_zero_without_corrob_local_evidence_stays_zero():
    raw, local = _scenario()
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 0})
    local["energy_kwh"] = 3.8  # inconsistent with 70->67% * 40kWh
    result = _rebuild(raw, local)
    assert result["energy_kwh"] == 0
    assert result["energy_estimated"] is False
    assert "energy_kwh" not in result["field_conflicts"]

    local["energy_kwh"] = 1.2
    local["start_soc"] = 67
    local["end_soc"] = 67
    equal_soc = _rebuild(raw, local)
    assert equal_soc["energy_kwh"] == 0

    unmatched = deepcopy(local)
    unmatched["start_time"] = "2026-09-30T10:09:18Z"
    unmatched["start_soc"], unmatched["end_soc"] = 70, 67
    no_match = _rebuild(raw, unmatched)
    assert no_match["energy_kwh"] == 0
    assert no_match["local_evidence_match"]["matched"] is False


def test_server_zero_uses_time_qualified_historic_capacity_when_no_local_trip_matches():
    raw, _local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [70, 67])
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 0})

    result = _rebuild(
        raw, None, capacity=40, capacity_source="recorder_capacity_sample"
    )

    assert result["energy_kwh"] == 1.2
    assert result["energy_estimated"] is True
    assert result["energy_source"] == "stellantis_trip_soc_capacity_estimate"
    assert result["field_sources"]["energy_kwh"] == result["energy_source"]
    assert result["field_conflicts"]["energy_kwh"] == {
        "server": 0,
        "soc_capacity_estimate": 1.2,
        "resolution": "valid_server_soc_with_historic_capacity",
    }
    assert "server_zero_conflicts_with_server_soc_capacity_estimate" in result["quality_flags"]
    assert result["raw_server"]["energyConsumptions"][-1]["consumption"] == 0


def test_reference_server_trips_use_their_own_historic_soc_energy_without_splitting_local_aggregate():
    cases = (
        ("2026-11-03T16:49:04Z", "2026-11-03T17:11:36Z", 20, 100, 89, 4.587, 22.94),
        ("2026-11-04T06:48:53Z", "2026-11-04T07:17:49Z", 23, 89, 77, 5.004, 21.76),
    )
    results = []
    for start, end, distance, soc_start, soc_end, expected_energy, expected_rate in cases:
        raw, _local = _scenario()
        raw["startedAt"], raw["stoppedAt"] = start, end
        raw["duration"] = int(
            (MODULE._parse_time(end) - MODULE._parse_time(start)).total_seconds()
        )
        raw["distance"] = distance
        raw["startMileage"] = 25000
        _set_pair(raw, "startEnergies", "Electric", "level", [soc_start, soc_end])
        raw["energyConsumptions"].append({"type": "Electric", "consumption": 0})

        result = _rebuild(
            raw, None, capacity=41.7, capacity_source="recorder_capacity_sample"
        )
        results.append(result)
        assert result["energy_kwh"] == expected_energy
        assert result["consumption_kwh_100km"] == expected_rate
        assert result["energy_estimated"] is True
        assert result["energy_source"] == "stellantis_trip_soc_capacity_estimate"
        assert result["raw_server"]["distance"] == distance
        assert result["raw_server"]["energyConsumptions"][-1]["consumption"] == 0

    assert (results[0]["soc_start"], results[0]["soc_end"]) == (100, 89)
    assert (results[1]["soc_start"], results[1]["soc_end"]) == (89, 77)
    assert sum(row["distance_km"] for row in results) == 43
    assert sum(row["energy_kwh"] for row in results) == 9.591


def test_server_soc_estimate_rejects_missing_duplicated_untrusted_or_incomplete_boundaries():
    raw, _local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [70, 67])
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 0})

    def estimate(candidate):
        return _rebuild(
            candidate, None, capacity=40, capacity_source="recorder_capacity_sample"
        )

    missing_start = deepcopy(raw)
    missing_start["startEnergies"] = [row for row in missing_start["startEnergies"] if row["type"] != "Electric"]
    assert estimate(missing_start)["energy_kwh"] == 0

    duplicated = deepcopy(raw)
    _set_pair(duplicated, "startEnergies", "Electric", "level", [70, 70])
    assert estimate(duplicated)["energy_kwh"] == 0

    invalid_soc = deepcopy(raw)
    _set_pair(invalid_soc, "startEnergies", "Electric", "level", [101, 67])
    assert estimate(invalid_soc)["energy_kwh"] == 0

    incomplete = deepcopy(raw)
    incomplete["done"] = False
    assert estimate(incomplete)["energy_kwh"] == 0

    no_odometer = deepcopy(raw)
    no_odometer.pop("startMileage", None)
    assert estimate(no_odometer)["energy_kwh"] == 0


def test_current_capacity_is_not_accepted_as_historical_capacity_for_trip_estimate():
    raw, _local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [70, 67])
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 0})
    manager = object.__new__(MODULE.ServerHistoryManager)
    manager.data = {"recorder_capacity_samples_archive": []}
    manager.metrics = None
    manager.entity_mapping = {"battery_capacity": "sensor.current_capacity"}
    manager.hass = types.SimpleNamespace(
        states=types.SimpleNamespace(
            get=lambda _entity: types.SimpleNamespace(state="41.7")
        )
    )

    capacity, source = manager._capacity_for_trip(raw)
    normalized = MODULE.normalize_trip(raw, capacity, source)
    canonical = MODULE.resolve_canonical_trip_fields([normalized], None)[0]

    assert capacity == 41.7
    assert source == "upstream_capacity_entity"
    assert canonical["energy_kwh"] == 0
    assert canonical["energy_estimated"] is False


def test_server_soc_capacity_fallback_rejects_non_historic_capacity_and_weak_soc_drop():
    raw, _local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [70, 67])
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 0})

    non_historic = _rebuild(raw, None, capacity=40)
    assert non_historic["energy_kwh"] == 0
    assert non_historic["energy_estimated"] is False

    stale_historic = _rebuild(
        raw, None, capacity=40, capacity_source="recorder_capacity_sample_stale"
    )
    assert stale_historic["energy_kwh"] == 0
    assert stale_historic["energy_estimated"] is False

    _set_pair(raw, "startEnergies", "Electric", "level", [70, 69])
    weak_delta = _rebuild(
        raw, None, capacity=40, capacity_source="recorder_capacity_sample"
    )
    assert weak_delta["energy_kwh"] == 0
    assert weak_delta["energy_estimated"] is False


def test_historic_capacity_lookup_keeps_older_samples_and_ignores_future_samples():
    manager = object.__new__(MODULE.ServerHistoryManager)
    manager.data = {
        "recorder_capacity_samples_archive": [
            {"time": "2026-09-01T10:00:00Z", "capacity_kwh": 42},
            {"time": "2026-10-01T10:00:00Z", "capacity_kwh": 39},
            {"time": "2026-10-02T10:00:00Z", "capacity_kwh": 38},
        ]
    }

    assert manager._historical_capacity("2026-10-01T10:00:00Z") == 39
    assert manager._historical_capacity("2026-10-20T10:00:00Z") == 38


def test_trip_capacity_selection_accepts_fourteen_day_boundary_but_not_stale_or_future():
    raw, _local = _scenario()

    def manager_with(samples):
        manager = object.__new__(MODULE.ServerHistoryManager)
        manager.data = {"recorder_capacity_samples_archive": samples}
        manager.metrics = None
        manager.entity_mapping = {}
        manager.hass = types.SimpleNamespace(
            states=types.SimpleNamespace(get=lambda _entity: None)
        )
        return manager

    exact_boundary = manager_with([
        {"time": "2026-09-17T10:09:16Z", "capacity_kwh": 40}
    ])
    assert exact_boundary._capacity_for_trip(raw) == (40, "recorder_capacity_sample")

    stale = manager_with([
        {"time": "2026-09-17T10:09:15Z", "capacity_kwh": 40}
    ])
    assert stale._capacity_for_trip(raw) == (40, "recorder_capacity_sample_stale")

    future_only = manager_with([
        {"time": "2026-10-01T10:09:17Z", "capacity_kwh": 40}
    ])
    assert future_only._capacity_for_trip(raw) == (None, None)


def test_missing_server_energy_uses_matched_local_estimate_only_after_trustworthy_match():
    raw, local = _scenario()
    local["energy_kwh"] = 1.2
    for edge in ("start", "end"):
        local["boundary_evidence"][edge].pop("residual_energy_kwh")
    result = _rebuild(raw, local)
    assert result["energy_kwh"] == 1.2
    assert result["energy_estimated"] is True
    assert result["energy_source"] == "resolved_trip_soc_capacity_estimate"

    # No local match => do not invent any electric energy.
    local["end_time"] = "2026-10-03T10:19:10Z"
    no_match = _rebuild(raw, local)
    assert no_match["energy_kwh"] is None


def test_missing_server_energy_uses_historic_capacity_without_conflict():
    raw, local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [70, 67])
    raw["energyConsumptions"] = []
    result = _rebuild(raw, None, capacity=40, capacity_source="recorder_capacity_sample")
    assert result["energy_kwh"] == 1.2
    assert result["energy_estimated"] is True
    assert result["energy_source"] == "stellantis_trip_soc_capacity_estimate"
    assert "energy_kwh" not in result["field_conflicts"]
    assert result["raw_server"]["energyConsumptions"] == []
    assert _rebuild(raw, None, capacity=40, capacity_source="upstream_capacity_entity")["energy_kwh"] is None
    local["energy_kwh"] = 1.2
    for edge in ("start", "end"):
        local["boundary_evidence"][edge].pop("residual_energy_kwh", None)
    matched = _rebuild(raw, local, capacity=40, capacity_source="recorder_capacity_sample")
    assert matched["energy_source"] != "stellantis_trip_soc_capacity_estimate"


def test_bad_local_trip_composite_cannot_override_a_server_zero():
    raw, local = _scenario()
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 0})
    local["energy_kwh"] = 1.2
    local["distance_km"] = 43
    local["duration_seconds"] = 52103
    local["end_time"] = "2026-10-02T00:37:41Z"
    no_match = _rebuild(raw, local)
    assert no_match["energy_kwh"] == 0
    assert no_match["local_evidence_match"]["matched"] is False


def test_soc_capacity_estimate_is_marked_and_provenanced_when_residual_is_absent():
    raw, local = _scenario()
    _set_pair(raw, "startEnergies", "Electric", "level", [70, 67])
    for edge in ("start", "end"):
        local["boundary_evidence"][edge].pop("residual_energy_kwh", None)

    result = _rebuild(raw, local)

    assert result["energy_kwh"] == 1.2
    assert result["energy_estimated"] is True
    assert result["energy_source"] == "resolved_trip_soc_capacity_estimate"
    assert result["field_sources"]["energy_kwh"] == "resolved_trip_soc_capacity_estimate"


def test_direct_fuel_survives_electric_conflict_and_local_delta_only_fills_missing():
    raw, local = _scenario()
    raw["energyConsumptions"][0].update({"consumption": 200, "avgConsumption": 400})
    result = _rebuild(raw, local)
    assert result["fuel_consumption_l"] == 2
    assert result["fuel_consumption_l_100km"] == 4
    assert result["field_sources"]["fuel_consumption_l"] == "stellantis_trip.energyConsumptions.Fuel.consumption"
    assert (result["fuel_level_start"], result["fuel_level_end"]) == (100, 100)

    raw, local = _scenario()
    raw["energyConsumptions"] = []
    local["end_fuel_total"] = 0.2
    local["boundary_evidence"]["end"]["fuel_consumption_total"]["value"] = 0.2
    filled = _rebuild(raw, local)
    assert filled["fuel_consumption_l"] == 0.2
    assert filled["fuel_consumption_l_100km"] == 9.52
    assert filled["field_sources"]["fuel_consumption_l"] == "sv_local_trip_fuel_total_delta"


def test_measured_zero_fuel_consumption_is_preserved():
    raw, local = _scenario()

    result = _rebuild(raw, local)

    assert result["fuel_consumption_l"] == 0
    assert result["field_sources"]["fuel_consumption_l"] == (
        "stellantis_trip.energyConsumptions.Fuel.consumption"
    )


def test_old_local_store_is_fallback_only_and_cannot_override_known_server_fields():
    raw, local = _scenario()
    local.pop("boundary_evidence")

    result = _rebuild(raw, local)

    assert (result["soc_start"], result["soc_end"]) == (67, 67)
    assert result["field_sources"]["soc_start"].startswith("stellantis_trip.")
    assert result["field_conflicts"]["soc_start"]["resolution"] == "ambiguous_server_retained"
    assert (result["electric_range_start_km"], result["electric_range_end_km"]) == (44, 44)
    assert result["field_sources"]["electric_range_start_km"].startswith("stellantis_trip.")
    assert result["energy_kwh"] is None


def test_old_local_store_may_fill_missing_server_field_but_marks_fallback():
    raw, local = _scenario()
    local.pop("boundary_evidence")
    electric_start = next(item for item in raw["startEnergies"] if item["type"] == "Electric")
    electric_start.pop("level")

    result = _rebuild(raw, local)

    assert result["soc_start"] == 70
    assert result["field_sources"]["soc_start"] == "sv_local_trip_boundary_fallback"
    assert result["soc_end"] == 67
    assert result["energy_kwh"] is None


def test_server_normalization_and_canonical_rebuild_keep_raw_payload_unchanged():
    raw, local = _scenario()
    before = deepcopy(raw)
    normalized = MODULE.normalize_trip(raw, 40, "fixture_capacity")
    assert raw == before
    result = _rebuild(raw, local)
    assert result["raw_server"] == before
    assert normalized["raw_server"] == before


def test_duplicate_fixture_contains_no_private_identifiers_or_coordinates():
    encoded = json.dumps(FIXTURE)
    for forbidden in ("VIN", "latitude", "longitude", "token", "account_id", "recipient"):
        assert forbidden.lower() not in encoded.lower()


def run():
    tests = [value for name, value in globals().items() if name.startswith("test_")]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print(f"{len(tests)} trip field resolution tests passed")




def test_server_zero_recovers_energy_from_persisted_metrics_soc_fields():
    raw, local = _scenario()
    raw["energyConsumptions"].append({"type": "Electric", "consumption": 0})
    local["soc_start"] = local.pop("start_soc")
    local["soc_end"] = local.pop("end_soc")
    local["energy_kwh"] = 1.2
    before = deepcopy(local)
    result = _rebuild(raw, local)
    assert result["energy_kwh"] == 1.2
    assert result["energy_estimated"] is True
    assert result["energy_source"] == "sv_matched_local_soc_capacity_estimate"
    assert result["energy_per_100_km"] == 57.14
    assert local == before
    local["soc_end"] = local["soc_start"]
    assert _rebuild(raw, local)["energy_kwh"] == 0
    local.pop("soc_end")
    assert _rebuild(raw, local)["energy_kwh"] == 0


def test_local_only_range_scenario_requires_qualified_boundary_evidence():
    from sv_dashboard.trip_field_resolution import local_range_trip_rows
    raw, local = _scenario()
    local["id"] = "synthetic-local"
    local["trip_type"] = "ev"
    local["capacity_source"] = "api"
    local["energy_kwh"] = 1.2
    before = deepcopy(local)
    rows = local_range_trip_rows([local])
    assert len(rows) == 1 and rows[0]["energy_estimated"] is True
    assert rows[0]["valid_for_statistics"] is True and local == before
    for changes in ({"capacity_source": "last_api"}, {"boundary_evidence": {}},
                    {"trip_type": "hybrid"}, {"energy_kwh": 7}):
        assert local_range_trip_rows([{**local, **changes}]) == []
    assert local_range_trip_rows([local, {**local, "id": "duplicate"}]) == []


def test_sqlite_statistics_fallback_preserves_history_readiness_and_raw_rows():
    import asyncio
    import tempfile
    from sv_dashboard.statistics_archive import write_statistics_snapshot, read_statistics_snapshot
    from sv_dashboard.monthly_statistics import interval_key, trip_interval

    async def executor(function, *args):
        return function(*args)

    async def flush():
        return True

    trip = {"id": "synthetic", "valid_for_statistics": True,
            "start_time": "2025-01-01T10:00:00Z", "end_time": "2025-01-01T10:20:00Z",
            "distance_km": 20, "energy_kwh": 3, "energy_estimated": False}
    temperatures = {interval_key(trip_interval(trip)): {"seconds": 1200, "degree_seconds": 12000}}
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "evidence.sqlite3"
        write_statistics_snapshot(path, "server", [trip], temperatures)
        manager = object.__new__(MODULE.ServerHistoryManager)
        manager.entity_mapping = {"battery": "sensor.fixture"}
        manager.metrics = types.SimpleNamespace(data={"trips": []},
            capabilities={"electric_energy": True, "fuel": False},
            evidence_archive=types.SimpleNamespace(started=True, path=path, async_flush=flush))
        manager.hass = types.SimpleNamespace(async_add_executor_job=executor,
            config=types.SimpleNamespace(time_zone="UTC"))
        manager.data = {"server_history_ready": False, "server_trips_raw": [],
                        "trips": [], "canonical_charges": []}
        asyncio.run(manager._async_range_fallback())
        assert manager.data["range_calibration"]["statistics_storage"] == "sqlite_snapshot"
        assert manager.data["range_calibration"]["reference_rate"] == 15
        assert manager.data["monthly_statistics_source"] == "server_archive"
        assert manager.data["monthly_consumption"][0]["ambient_temperature_c"] == 10
        assert manager.data["server_history_ready"] is False
        assert manager.data["trips"] == [] and manager.data["server_trips_raw"] == []
        # A successful but empty server response is not a deletion.
        asyncio.run(manager._async_monthly_statistics())
        assert manager.data["range_calibration"]["statistics_storage"] == "sqlite_snapshot"
        assert len(read_statistics_snapshot(path, "server")[0]) == 1
        # Known local raw history which is now wholly invalid must not revive
        # the previous compact cohort.
        manager.data["server_trips_raw"] = [{"id": "invalid", "startedAt": "2025-01-01T10:00:00Z"}]
        asyncio.run(manager._async_range_fallback())
        assert manager.data["range_calibration"]["mode"] == "unavailable"
        assert read_statistics_snapshot(path, "server") == ([], {}, [])
        assert manager.data["server_history_ready"] is False
        assert manager.data["server_trips_raw"][0]["id"] == "invalid"


def test_operator_trip_recovery_survives_startup_and_statistic_rebuild():
    """Actual persisted evidence + unchanged raw archive, including offline startup."""
    import asyncio
    import tempfile
    from sv_dashboard.evidence_archive import TRIP_RECOVERY_KIND, encode, write_records, read_trip_recoveries
    from sv_dashboard.history_archive import empty_trip_archive, merge_trip_versions
    from sv_dashboard.statistics_archive import read_statistics_snapshot
    from sv_dashboard.monthly_statistics import monthly_consumption

    async def executor(function, *args):
        return function(*args)

    async def flush():
        return True

    def raw(identity, start, end, mileage, level):
        return {"id": identity, "startedAt": start, "stoppedAt": end,
                "startMileage": mileage, "distance": 10, "duration": 1200,
                "startEnergies": [{"type": "Electric", "level": level}],
                "endEnergies": [{"type": "Electric", "level": level - 4}],
                "energyConsumptions": [{"type": "Electric", "consumption": 1500}]}

    left = raw("synthetic-left", "2025-01-01T10:00:00Z", "2025-01-01T10:20:00Z", 1000, 80)
    right = raw("synthetic-right", "2025-01-01T11:00:00Z", "2025-01-01T11:20:00Z", 1020, 72)
    local = {"id": "synthetic-selected", "start_time": "2025-01-01T10:30:00Z",
             "end_time": "2025-01-01T10:50:00Z", "duration_seconds": 1200,
             "start_mileage": 1010, "end_mileage": 1020, "distance_km": 10,
             "energy_kwh": 1.5, "capacity_kwh": 40, "soc_start": 76, "soc_end": 72}
    originals = deepcopy([left, right])
    archived = merge_trip_versions(empty_trip_archive(), originals)
    saved = []
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "evidence.sqlite3"
        write_records(path, [encode(TRIP_RECOVERY_KIND, local["id"], local)])
        manager = object.__new__(MODULE.ServerHistoryManager)
        manager.entity_mapping = {"battery": "sensor.fixture"}
        manager.metrics = types.SimpleNamespace(data={"trips": [], "charges": []},
            capabilities={"electric_energy": True, "fuel": False},
            evidence_archive=types.SimpleNamespace(started=True, path=path, async_flush=flush))
        manager.hass = types.SimpleNamespace(async_add_executor_job=executor,
            config=types.SimpleNamespace(time_zone="UTC"))
        manager.data = manager._empty_data()
        manager._curve_data = manager._empty_curve_data()
        manager._entities = []
        manager._operator_trip_recoveries = []
        manager._capacity_for_trip = lambda _raw: (40, "fixture_capacity")
        manager._resolve_upstream = lambda: (None, None)
        manager._load_curve_store = flush

        stored = {**manager._empty_data(), "server_trips_raw": deepcopy(originals)}
        async def load():
            return deepcopy(stored)
        async def load_archive():
            return deepcopy(archived)
        async def save(data):
            saved.append(deepcopy(data))
        manager._store = types.SimpleNamespace(async_load=load, async_save=save)
        manager._trip_archive_store = types.SimpleNamespace(async_load=load_archive, async_save=save)

        # Raw history is already present and equal to the independent archive.
        # Startup must still rebuild before the upstream availability check.
        asyncio.run(manager._async_initialize_once())
        assert manager.data["server_history_ready"] is False
        assert manager.data["operator_trip_recovery_status"] == "ok"
        assert manager.data["operator_trip_recovery_count"] == 1
        assert [row["id"] for row in manager.data["recovered_local_trips"]] == ["local-gap:synthetic-selected"]
        assert len(manager.data["canonical_trips"]) == 2
        assert len(manager.data["trips"]) == 3
        assert manager.data["server_trips_raw"] == originals
        assert read_trip_recoveries(path) == [local]
        snapshot = read_statistics_snapshot(path, "server")
        assert len(snapshot[0]) == 3
        assert snapshot[0][1]["energy_estimated"] is True
        row, = monthly_consumption(snapshot[0], snapshot[1], "UTC")
        assert row["trip_count"] == 3 and row["distance_km"] == 30
        assert row["energy_kwh"] == 4.5
        assert manager.data["range_calibration"]["trip_count"] == 3

        # A copy in the current metrics working set must not make the gap
        # ambiguous or count the journey twice. Repeated rebuild is idempotent.
        manager.metrics.data["trips"] = [deepcopy(local)]
        manager._rebuild_canonical()
        manager._rebuild_canonical()
        assert len(manager.data["recovered_local_trips"]) == 1
        asyncio.run(manager._async_monthly_statistics())
        assert len(read_statistics_snapshot(path, "server")[0]) == 3

        # If the server subsequently supplies that exact physical journey,
        # the derived gap disappears; only the real server trip is counted.
        middle = raw("synthetic-middle", local["start_time"], local["end_time"], 1010, 76)
        manager.data["server_trips_raw"] = [left, middle, right]
        manager._rebuild_canonical()
        assert manager.data["recovered_local_trips"] == []
        assert len(manager.data["trips"]) == 3
        asyncio.run(manager._async_monthly_statistics())
        snapshot = read_statistics_snapshot(path, "server")
        assert len(snapshot[0]) == 3
        assert all(not trip["energy_estimated"] for trip in snapshot[0])
        assert read_trip_recoveries(path) == [local]
        assert manager.data["server_trips_raw"] == [left, middle, right]

        # A failed read cannot erase the previously read selection or
        # replace the last complete committed statistics cohort.
        manager.metrics.evidence_archive.path = Path(directory) / "missing.sqlite3"
        assert asyncio.run(manager._async_load_operator_trip_recoveries()) is False
        assert manager.data["operator_trip_recovery_status"] == "read_failed"
        assert manager._operator_trip_recoveries == [local]
        manager.metrics.evidence_archive.path = path
        asyncio.run(manager._async_save_statistics("server", [], {}, []))
        assert read_statistics_snapshot(path, "server") == snapshot
        assert manager.data["statistics_archive"]["status"] == "recovery_read_failed"


if __name__ == "__main__":
    test_sqlite_statistics_fallback_preserves_history_readiness_and_raw_rows()
    test_local_only_range_scenario_requires_qualified_boundary_evidence()
    test_missing_server_energy_uses_historic_capacity_without_conflict()
    run()
