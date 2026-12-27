"""Standalone regression coverage for the monthly statistics contract."""
from datetime import datetime, timezone
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("monthly_statistics", Path(__file__).parents[1] / "custom_components/sv_dashboard/monthly_statistics.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def trip(key, start, end, distance, energy, estimated=False, valid=True):
    return {"id": key, "start_time": start, "end_time": end, "distance_km": distance,
            "energy_kwh": energy, "energy_estimated": estimated, "valid_for_statistics": valid}


def at(value):
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


a = trip("a", "2026-10-31T23:30:00Z", "2026-10-31T23:50:00Z", 10, 2, True)
b = trip("b", "2026-11-01T10:00:00Z", "2026-11-01T10:10:00Z", 30, 3)
zero = trip("zero", "2026-11-01T11:00:00Z", "2026-11-01T11:10:00Z", 10, 0)
bad = trip("bad", "2026-11-01T12:00:00Z", "2026-11-01T12:10:00Z", 50, 20, valid=False)
samples = [(at("2026-10-31T23:25:00"), 0), (at("2026-10-31T23:40:00"), 10),
           (at("2026-11-01T09:00:00"), 30), (at("2026-11-01T10:00:00"), 20),
           (at("2026-11-01T10:05:00"), None)]
archive = m.observe_trip_temperatures([a,b,zero,bad], samples)
row, = m.monthly_consumption([a,b,zero,bad,a], archive, "Europe/Berlin")
assert row["month"] == "2026-11"
assert row["consumption_kwh_100km"] == 12.5
assert row["energy_coverage"] == .8
assert row["estimated_energy_share"] == .4
assert row["trip_count"] == 3 and row["energy_trip_count"] == 2
assert row["temperature_coverage"] == round(25/30,4)
assert row["ambient_temperature_c"] == 8
assert m.observe_trip_temperatures([a,b], [], archive) == archive
assert m.monthly_consumption([a], {}, "Europe/Berlin")[0]["ambient_temperature_c"] is None
assert m.monthly_consumption([a], {}, "UTC")[0]["month"] == "2026-10"
assert m.monthly_consumption([zero], {}, "Europe/Berlin")[0]["consumption_kwh_100km"] is None
assert m.celsius(32, "°F") == 0 and m.celsius(-5, "°C") == -5
assert m.celsius("unavailable", "°C") is None and m.celsius(20, None) is None
changed = {**a, "end_time": "2026-10-31T23:51:00Z"}
assert m.monthly_consumption([changed], archive, "Europe/Berlin")[0]["ambient_temperature_c"] is None
stale = m.observe_trip_temperatures([b], [(at("2026-11-01T09:00:00"), 25)])
assert stale == {}
print("Monthly statistics tests passed")


from datetime import timedelta
assert m.range_calibration([zero, bad], {})["mode"] == "unavailable"
fallback = m.range_calibration([a,b], archive)
assert fallback["mode"] == "scenario" and fallback["reference_rate"] == 12.5
assert fallback["reference_temperature_c"] is None
trips, thermal = [], {}
for idx in range(80):
    start = at("2026-09-01T00:00:00") + timedelta(days=idx)
    distance = [10, 40, 16, 60][idx % 4]
    temp = [0, 4, 16, 20, 5, 15, -3, 12][(idx // 4) % 8]
    seconds = distance * 60
    end = start + timedelta(seconds=seconds)
    energy = distance * (13 + .3 * m._cold(temp)) / 100 + 1.25 * m._startup(temp, seconds)
    row = trip(str(idx), start.isoformat(), end.isoformat(), distance, energy)
    trips.append(row)
    thermal[m.interval_key((start,end))] = {"seconds": seconds, "degree_seconds": temp*seconds}
fit = m.range_calibration(trips, thermal)
assert fit["mode"] == "fitted", fit
# All rows have the same 60 km/h speed, so base and speed are not
# independently identifiable. Check their combined prediction, not the
# coefficients separately. The independent prior test below uses <=50 km/h.
assert abs(fit["base_rate"] + fit["speed_slope"]*m._speed_term(60) - 13) < .6
assert abs(fit["cold_slope"] - .3) < .11
assert abs(fit["startup_kwh"] - 1.25) <= .5
assert fit["model_version"] == 2
assert fit["holdout_error_rate"] < fit["holdout_baseline_error_rate"]
assert m.range_calibration(trips, {})["mode"] == "scenario"
print("Range calibration tests passed")


# Reproducible, entirely synthetic broad-speed cohort. Daily holdout never
# learns from the day being predicted.
synthetic, thermal = [], {}
for day in range(90):
    for j in range(3):
        speed = [30, 60, 90, 120][(day + j) % 4]
        distance = [12, 45, 28, 70][(day * 3 + j) % 4]
        temp = -5 + (day * 7 + j * 3) % 31
        start = at("2025-01-01T04:00:00") + timedelta(days=day, hours=j*5)
        seconds = distance * 3600 / speed
        end = start + timedelta(seconds=seconds)
        energy = distance * (15 + .25*m._cold(temp) + .8*m._speed_term(speed))/100 + .75*m._startup(temp,seconds)
        row = trip(f"synthetic-{day}-{j}", start.isoformat(), end.isoformat(), distance, energy)
        synthetic.append(row)
        thermal[m.interval_key((start,end))] = {"seconds": seconds, "degree_seconds": temp*seconds}
fit = m.range_calibration(synthetic, thermal, timezone_name="Europe/Berlin")
assert fit["mode"] == "fitted" and fit["model_version"] == 2, fit
pred = fit["base_rate"] + fit["cold_slope"]*10 + fit["speed_slope"]*m._speed_term(100)
assert abs(pred-23.5)/23.5 < .05, fit
assert fit["holdout_count"] >= 5 and fit["holdout_distance_km"] >= 200
assert fit["holdout_error_rate"] <= .95 * fit["holdout_baseline_error_rate"]
assert fit["fast_distance_km"] > 100
assert m.range_calibration(synthetic, {})["mode"] == "scenario"
assert m.range_calibration(synthetic[:3], thermal)["mode"] == "scenario"
assert m.range_calibration([], {})["mode"] == "unavailable"
assert m.range_calibration(synthetic, thermal)["reference_speed_term"] >= 0

# Correction stays strictly in the calibration, including the 600 s bound.
from copy import deepcopy
row = {**trip("fixture", "2025-01-01T12:00:00Z", "2025-01-01T12:20:00Z", 20, 2, True),
       "soc_start": 70, "soc_end": 65, "capacity_kwh": 40}
charge = {"quality": "observed", "start_time": "2025-01-01T11:00:00Z",
          "end_time": "2025-01-01T12:01:40Z", "soc_end": 75}
before = deepcopy(row)
r = m.range_calibration([row], {}, [charge])
assert r["corrected_start_soc_count"] == 1 and r["reference_rate"] == 20
assert row == before
r = m.range_calibration([row], {}, [{**charge, "end_time": "2025-01-01T12:11:40Z"}])
assert r["corrected_start_soc_count"] == 0 and r["reference_rate"] == 10
assert m.range_calibration([{**row, "capacity_kwh": None}], {}, [charge])["mode"] == "unavailable"
assert m.range_calibration([row], {}, [{**charge, "quality": "inferred"}])["corrected_start_soc_count"] == 0
print("Range model v2 / sparse evidence tests passed")


slow = [(20, 3.0, 15, 1800, at("2025-01-01T00:00:00")) for _ in range(25)]
assert abs(m._fit(slow)[2] - .7) < 1e-10
local = m.range_calibration(synthetic, thermal, timezone_name="Europe/Berlin", allow_fit=False)
assert local["mode"] == "scenario" and local["fit_readiness"] == "local_only"
