"""Run the actual journal and calculator against private-free synthetic data."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import types

package = types.ModuleType("sv_dashboard")
package.__path__ = [str(Path(__file__).parents[1] / "custom_components/sv_dashboard")]
sys.modules["sv_dashboard"] = package
from sv_dashboard import evidence_archive as evidence
from sv_dashboard import monthly_statistics as monthly
from sv_dashboard import statistics_archive as archive

start = datetime(2025, 1, 1, 12, tzinfo=timezone.utc)
end = start + timedelta(minutes=20)
key = monthly.interval_key((start, end))
trip = {"id": "fixture-trip", "valid_for_statistics": True, "start_time": start.isoformat(),
        "end_time": end.isoformat(), "distance_km": 20, "energy_kwh": 2,
        "energy_estimated": True, "energy_source": "estimated", "soc_start": 70,
        "soc_end": 65, "capacity_kwh": 40, "raw_server": {"secret": "not copied"},
        "latitude": 10, "longitude": 20}
charge = {"quality": "observed", "start_time": (start-timedelta(hours=1)).isoformat(),
          "end_time": (start+timedelta(seconds=100)).isoformat(), "soc_end": 75,
          "samples": [{"private": "not copied"}]}
thermal = {key: {"seconds": 1200, "degree_seconds": 6000}}
def telemetry(entity, signal, at, value, unit):
    row = {"entity_id": entity, "signal": signal, "received_at": at.isoformat(),
           "value": value, "attributes": {"unit_of_measurement": unit}}
    return evidence.encode("telemetry", entity+"|"+at.isoformat(), row)

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "vehicle.sqlite3"
    rows = [
        telemetry("sensor.temp","temperature",start-timedelta(minutes=5),41,"°F"),
        telemetry("sensor.temp","temperature",start+timedelta(minutes=10),5,"°C"),
        telemetry("sensor.other","temperature",start,99,"°C"),
        telemetry("sensor.temp","temperature",end+timedelta(seconds=1),20,"°C"),
        telemetry("sensor.cap","battery_capacity",start-timedelta(days=1),40,"kWh"),
        telemetry("sensor.cap","battery_capacity",start,42,"Ah"),
        telemetry("sensor.cap","battery_capacity",end,41,"kWh"),
        evidence.encode("local_trip","old",{"id":"old","distance_km":4}),
        evidence.encode("local_trip","conflict",{"id":"conflict","distance_km":5}),
        evidence.encode("local_trip","conflict",{"id":"conflict","distance_km":6}),
    ]
    evidence.write_records(path,rows)
    assert archive.read_statistics_snapshot(path,"server") is None
    samples = archive.read_statistics_observations(path,"sensor.temp","temperature",start-timedelta(minutes=15),end)
    assert [v for _,v in samples] == [5,5]
    assert monthly.observe_trip_temperatures([trip],samples)[key] == thermal[key]
    capacity = archive.read_statistics_observations(path,"sensor.cap","battery_capacity",start-timedelta(days=14),start)
    assert [v for _,v in capacity] == [40,None]
    assert archive.merge_observations([(start,5)],[(start,6)],[(start,5)]) == [(start,None)]
    assert {row["id"] for row in archive.read_local_trip_evidence(path,[{"id":"live"}])} == {"old","live"}
    assert archive.read_local_trip_evidence(path,[{"id":"conflict","distance_km":7}])[-1]["distance_km"] == 7
    assert archive.write_statistics_snapshot(path,"server",[trip],thermal,[charge]) == 1
    before = evidence.read_cursor(path)[1]
    archive.write_statistics_snapshot(path,"server",[trip],thermal,[charge])
    assert evidence.read_cursor(path)[1] == before
    restored = archive.read_statistics_snapshot(path,"server")
    assert restored[1] == thermal
    assert monthly.monthly_consumption(restored[0],restored[1],"UTC") == monthly.monthly_consumption([trip],thermal,"UTC")
    assert monthly.range_calibration(*restored) == monthly.range_calibration([trip],thermal,[charge])
    with sqlite3.connect(path) as db:
        payload = " ".join(row[0] for row in db.execute("SELECT payload FROM evidence WHERE kind LIKE 'statistics_%'"))
        assert "not copied" not in payload and "latitude" not in payload and "fixture-trip" not in payload
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        # Standard SQLite online backup includes both facts and the pointer.
        with sqlite3.connect(Path(directory)/"backup.sqlite3") as backup:
            db.backup(backup)
    assert archive.read_statistics_snapshot(Path(directory)/"backup.sqlite3","server") == restored
    # A corrected authoritative cohort replaces only the pointer, not evidence.
    archive.write_statistics_snapshot(path,"server",[{**trip,"energy_kwh":3}],thermal)
    assert archive.read_statistics_snapshot(path,"server")[0][0]["energy_kwh"] == 3
    assert evidence.read_cursor(path)[1] > before
    archive.write_statistics_snapshot(path,"local",[trip],{},[])
    archive.write_statistics_snapshot(path,"server",[],{},[])
    assert archive.read_statistics_snapshot(path,"server") == ([],{},[])
    assert len(archive.read_statistics_snapshot(path,"local")[0]) == 1
    with sqlite3.connect(path) as db:
        db.execute("UPDATE metadata SET value=? WHERE key='statistics_snapshot:local'", (json.dumps({"schema":1,"refs":[["statistics_trip","local|missing","bad"]]}),))
    try:
        archive.read_statistics_snapshot(path,"local")
    except ValueError:
        pass
    else:
        raise AssertionError("incomplete committed cohort must not be used")
print("Statistics archive roundtrip, evidence, backup, revision and sparse-input tests passed")
