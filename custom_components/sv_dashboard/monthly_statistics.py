"""Distance-weighted BEV consumption and time-weighted ambient observations.

No weather extrapolation, assumed battery temperature, or new vehicle calls.
All persisted evidence is derived from canonical trip boundaries and HA Recorder.
"""
from __future__ import annotations

from bisect import bisect_right
from datetime import datetime, timedelta, timezone
import math
from typing import Any
from zoneinfo import ZoneInfo

MAX_OBSERVATION_AGE = timedelta(minutes=15)


def number(value: Any) -> float | None:
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return result if math.isfinite(result) and not isinstance(value, bool) else None


def instant(value: Any) -> datetime | None:
    try:
        result = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return result.astimezone(timezone.utc) if result.utcoffset() is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def celsius(value: Any, unit: Any) -> float | None:
    result = number(value)
    if result is None:
        return None
    if unit == "°F":
        result = (result - 32) * 5 / 9
    elif unit != "°C":
        return None
    return result if -70 <= result <= 70 else None


def trip_interval(trip: dict) -> tuple[datetime, datetime] | None:
    begin, end = instant(trip.get("start_time")), instant(trip.get("end_time"))
    return (begin, end) if begin is not None and end is not None and begin < end else None


def eligible_trip(trip: dict) -> bool:
    distance = number(trip.get("distance_km"))
    return trip.get("valid_for_statistics") is True and distance is not None and distance > 0


def interval_key(interval: tuple[datetime, datetime]) -> str:
    return "|".join(value.isoformat() for value in interval)


def observe_trip_temperatures(trips: list[dict], observations: list[tuple[datetime, float | None]],
                              archived: dict | None = None) -> dict:
    """Preserve exact-boundary summaries if the Recorder has since purged data.

    Each actual observation can cover at most 15 minutes forward, never past
    the next observation (including unknown). Only the trip intersection counts.
    HA observation time is not a claim of upstream measurement freshness.
    """
    archive = dict(archived or {})
    ordered = sorted({t: v for stamp, v in observations if (t := instant(stamp)) is not None}.items())
    times = [time for time, _ in ordered]
    for trip in trips:
        if not eligible_trip(trip) or not (interval := trip_interval(trip)):
            continue
        start, end = interval
        seconds = degree_seconds = 0.0
        index = max(0, bisect_right(times, start) - 1)
        while index < len(ordered):
            time, value = ordered[index]
            if time >= end:
                break
            following = times[index + 1] if index + 1 < len(times) else end
            span = (min(end, following, time + MAX_OBSERVATION_AGE) - max(start, time)).total_seconds()
            if span > 0 and value is not None:
                seconds += span
                degree_seconds += span * value
            index += 1
        key = interval_key(interval)
        previous = archive.get(key, {})
        # A retained fuller historical observation wins over a purged prefix.
        if seconds > 0 and seconds >= (number(previous.get("seconds")) or 0):
            archive[key] = {"seconds": seconds, "degree_seconds": degree_seconds}
    return archive


def monthly_consumption(trips: list[dict], temperatures: dict, timezone_name: str) -> list[dict]:
    tz = ZoneInfo(timezone_name)
    months: dict[str, dict] = {}
    seen = set()
    for trip in trips:
        if not eligible_trip(trip) or not (interval := trip_interval(trip)):
            continue
        identity = trip.get("id") or trip.get("server_id") or interval_key(interval)
        if identity in seen:
            continue
        seen.add(identity)
        start, end = interval
        month = start.astimezone(tz).strftime("%Y-%m")
        bucket = months.setdefault(month, {"month": month, "trip_count": 0, "energy_trip_count": 0,
            "distance_km": 0.0, "energy_distance_km": 0.0, "energy_kwh": 0.0,
            "estimated_energy_kwh": 0.0, "driving_seconds": 0.0,
            "temperature_seconds": 0.0, "degree_seconds": 0.0})
        distance = number(trip.get("distance_km"))
        bucket["trip_count"] += 1
        bucket["distance_km"] += distance
        energy = number(trip.get("energy_kwh"))
        # Zero is not proof of zero physical transfer in the present trip contract.
        if energy is None or energy <= 0:
            continue
        bucket["energy_trip_count"] += 1
        bucket["energy_distance_km"] += distance
        bucket["energy_kwh"] += energy
        if trip.get("energy_estimated") is True:
            bucket["estimated_energy_kwh"] += energy
        duration = (end - start).total_seconds()
        bucket["driving_seconds"] += duration
        sample = temperatures.get(interval_key(interval), {})
        seconds, degrees = number(sample.get("seconds")), number(sample.get("degree_seconds"))
        if seconds is not None and 0 < seconds <= duration and degrees is not None and abs(degrees) <= 70 * seconds:
            bucket["temperature_seconds"] += seconds
            bucket["degree_seconds"] += degrees
    result = []
    for month in sorted(months):
        row = months[month]
        distance, energy = row["energy_distance_km"], row["energy_kwh"]
        seconds, duration = row["temperature_seconds"], row["driving_seconds"]
        row["consumption_kwh_100km"] = round(100 * energy / distance, 2) if distance else None
        row["ambient_temperature_c"] = round(row.pop("degree_seconds") / seconds, 2) if seconds else None
        row.pop("degree_seconds", None)
        row["energy_coverage"] = round(distance / row["distance_km"], 4)
        row["estimated_energy_share"] = round(row["estimated_energy_kwh"] / energy, 4) if energy else None
        row["temperature_coverage"] = round(seconds / duration, 4) if duration else None
        result.append(row)
    return result


def _cold(temp: float) -> float:
    return max(0.0, min(35.0, 15.0 - temp))


def _startup(temp: float, seconds: float) -> float:
    return min(1.0, _cold(temp) / 15.0) * min(1.0, seconds / 900.0)


_PRIORS = (14.0, .30, .70, .50)
_RIDGE_WEIGHTS = (20.0, 2000.0, 400.0, 1.0)
_BOUNDS = ((6.0, 40.0), (0.0, .8), (0.0, 1.5), (0.0, 3.0))


def _speed_term(speed: float) -> float:
    return max(0.0, min(speed, 130.0) ** 2 - 2500.0) / 1000.0


def _features(row: tuple) -> tuple[float, ...]:
    distance, _, temp, seconds, _ = row
    return (1.0, _cold(temp), _speed_term(distance * 3600 / seconds),
            100 * _startup(temp, seconds) / distance)


def _normal_equations() -> tuple[list, list]:
    # Explicit engineering priors, not vehicle measurements. Their influence
    # decreases as independently observed driving distance accumulates.
    return ([[weight if i == j else 0.0 for j in range(4)]
             for i, weight in enumerate(_RIDGE_WEIGHTS)],
            [weight * prior for weight, prior in zip(_RIDGE_WEIGHTS, _PRIORS)])


def _accumulate(a: list, b: list, rows: list[tuple]) -> None:
    for row in rows:
        distance, energy = row[:2]
        features = _features(row)
        y = 100 * energy / distance
        for i in range(4):
            b[i] += distance * features[i] * y
            for j in range(4):
                a[i][j] += distance * features[i] * features[j]


def _solve(a: list, b: list) -> tuple[float, ...]:
    matrix = [list(row) + [value] for row, value in zip(a, b)]
    for i in range(4):
        pivot = max(range(i, 4), key=lambda k: abs(matrix[k][i]))
        matrix[i], matrix[pivot] = matrix[pivot], matrix[i]
        divisor = matrix[i][i]
        # Positive ridge weights make the normal equations nonsingular.
        if not math.isfinite(divisor) or abs(divisor) < 1e-12:
            return _PRIORS
        matrix[i] = [value / divisor for value in matrix[i]]
        for k in range(4):
            if k != i:
                factor = matrix[k][i]
                matrix[k] = [value - factor * other
                             for value, other in zip(matrix[k], matrix[i])]
    return tuple(max(lo, min(hi, row[4])) for row, (lo, hi) in zip(matrix, _BOUNDS))


def _fit(rows: list[tuple]) -> tuple[float, ...]:
    a, b = _normal_equations()
    _accumulate(a, b, rows)
    return _solve(a, b)


def _predict(row: tuple, params: tuple[float, ...]) -> float:
    return row[0] * sum(x * coefficient for x, coefficient in zip(_features(row), params)) / 100


def _cohort_ready(rows: list[tuple]) -> bool:
    return (len(rows) >= 20 and sum(row[0] for row in rows) >= 300
            and max(row[2] for row in rows) - min(row[2] for row in rows) >= 8)


def _walk_forward(rows: list[tuple], timezone_name: str) -> tuple[float, float, int, float]:
    """Evaluate whole local days against only earlier days, incrementally."""
    tz = ZoneInfo(timezone_name)
    days = {}
    for row in sorted(rows, key=lambda row: row[4]):
        days.setdefault(row[4].astimezone(tz).date(), []).append(row)
    a, b = _normal_equations()
    count = 0
    distance = energy = error = baseline_error = tested_distance = 0.0
    tested_days = 0
    for day in days.values():
        day_distance = sum(row[0] for row in day)
        day_energy = sum(row[1] for row in day)
        if count >= 20 and distance >= 300 and day_distance >= 20:
            params = _solve(a, b)
            prediction = sum(_predict(row, params) for row in day)
            error += abs(prediction - day_energy)
            baseline_error += abs(day_distance * energy / distance - day_energy)
            tested_days += 1
            tested_distance += day_distance
        # The complete test day enters the training set only afterwards.
        _accumulate(a, b, day)
        count += len(day)
        distance += day_distance
        energy += day_energy
    if not tested_distance:
        return 0.0, 0.0, 0, 0.0
    return 100 * error / tested_distance, 100 * baseline_error / tested_distance, tested_days, tested_distance


def _observed_charge_ends(charges: list[dict] | None) -> list[tuple]:
    """Only observed physical charging, never inferred parking windows."""
    result = []
    for charge in charges or []:
        if not isinstance(charge, dict) or charge.get("quality") != "observed" or charge.get("active"):
            continue
        interval = trip_interval(charge)
        soc = number(charge.get("soc_end"))
        if interval and soc is not None and 0 <= soc <= 100:
            result.append((*interval, soc))
    return sorted(result)


def _calibration_energy(trip: dict, interval: tuple, observed_charges: list[tuple]) -> tuple[float | None, bool]:
    """Correct a stale start SOC for calibration only; never modify a trip."""
    energy = number(trip.get("energy_kwh"))
    start_soc, end_soc = number(trip.get("soc_start")), number(trip.get("soc_end"))
    if start_soc is None or end_soc is None or not (0 <= end_soc <= 100 and 0 <= start_soc <= 100):
        return energy, False
    start = interval[0]
    matches = [soc for begin, end, soc in observed_charges
               if begin < start < end and (end - start).total_seconds() <= 600
               and soc > start_soc and soc > end_soc]
    if not matches:
        return energy, False
    if len(matches) != 1:
        return None, False
    capacity = number(trip.get("capacity_kwh"))
    if capacity is None or not 0 < capacity <= 200:
        return None, False
    return (matches[0] - end_soc) * capacity / 100, True


def range_calibration(trips: list[dict], temperatures: dict, charges: list[dict] | None = None,
                      timezone_name: str = "UTC", *, allow_fit: bool = True) -> dict:
    """Return compact calibration only; no raw trips or locations in the model.

    Prefer a chronological holdout that beats a distance-only baseline.
    Otherwise expose a historical reference cohort and explicit scenario
    assumptions; never imply a fitted temperature response from sparse data.
    """
    all_rows, matched, seen = [], [], set()
    observed_charges = _observed_charge_ends(charges)
    corrected_count = estimated_count = 0
    eligible_count = 0
    for trip in trips:
        if not eligible_trip(trip) or not (interval := trip_interval(trip)):
            continue
        identity = trip.get("id") or trip.get("server_id") or interval_key(interval)
        if identity in seen:
            continue
        seen.add(identity)
        eligible_count += 1
        distance = number(trip.get("distance_km"))
        energy, corrected = _calibration_energy(trip, interval, observed_charges)
        seconds = (interval[1] - interval[0]).total_seconds()
        # Very short or implausible rates are unreliable for model fitting.
        if distance is None or distance < 2 or energy is None or energy <= 0 or not 3 <= 100 * energy / distance <= 80:
            continue
        if not 60 <= seconds <= 86400 or distance * 3600 / seconds > 200:
            continue
        sample = temperatures.get(interval_key(interval), {})
        covered, degrees = number(sample.get("seconds")), number(sample.get("degree_seconds"))
        temp = degrees / covered if covered and degrees is not None and .5 * seconds <= covered <= seconds else None
        if temp is not None and not -40 <= temp <= 50:
            temp = None
        row = (distance, energy, temp, seconds, interval[0])
        corrected_count += int(corrected)
        estimated_count += int(corrected or trip.get("energy_estimated") is True)
        all_rows.append(row)
        if temp is not None:
            matched.append(row)
    if not all_rows:
        return {"mode": "unavailable", "trip_count": 0, "temperature_trip_count": 0,
                "eligible_trip_count": eligible_count, "corrected_start_soc_count": 0,
                "estimated_trip_count": 0, "fit_readiness": "no_energy_trips"}
    long = [row for row in all_rows if row[0] >= 30]
    cohort = long if len(long) >= 3 and sum(row[0] for row in long) >= 100 else all_rows
    known = [row for row in cohort if row[2] is not None]
    # Use one consistent cohort for the rate and reference temperature.
    if len(known) >= 3 and sum(row[0] for row in known) >= .5 * sum(row[0] for row in cohort):
        cohort = known
    else:
        known = []
    distance = sum(row[0] for row in cohort)
    energy = sum(row[1] for row in cohort)
    ref = sum(row[0] * row[2] for row in cohort) / distance if known else None
    result = {
        "mode": "scenario", "trip_count": len(all_rows), "temperature_trip_count": len(matched),
        "eligible_trip_count": eligible_count, "estimated_trip_count": estimated_count,
        "corrected_start_soc_count": corrected_count,
        "temperature_distance_km": round(sum(row[0] for row in matched), 2),
        "speed_slope": .7,
        "reference_speed_term": round(sum(row[0] * _speed_term(row[0] * 3600 / row[3])
                                          for row in cohort) / distance, 4),
        "fit_readiness": "insufficient_temperature_evidence",
        "reference_trip_count": len(cohort), "reference_distance_km": round(distance, 2),
        "reference_rate": round(100 * energy / distance, 3),
        "reference_temperature_c": round(ref, 2) if ref is not None else None,
        "reference_mean_distance_km": round(distance / len(cohort), 2),
        "reference_startup_per_100km": round(100 * sum(_startup(row[2], row[3]) for row in cohort) / distance, 4) if known else None,
        "reference_cold_degree": round(sum(row[0] * _cold(row[2]) for row in cohort) / distance, 3) if known else None,
        "long_trip_reference": cohort is long or all(row[0] >= 30 for row in cohort),
        "min_temperature_c": min((row[2] for row in matched), default=None),
        "max_temperature_c": max((row[2] for row in matched), default=None),
    }
    if not allow_fit:
        result["fit_readiness"] = "local_only"
        return result
    ordered = sorted(matched, key=lambda row: row[4])
    if not _cohort_ready(ordered):
        return result
    error, base_error, days, tested_distance = _walk_forward(ordered, timezone_name)
    result.update({"holdout_count": days, "holdout_distance_km": round(tested_distance, 2)})
    if days < 5 or tested_distance < 200:
        result["fit_readiness"] = "insufficient_holdout_days"
        return result
    result.update({"holdout_error_rate": round(error, 3),
                   "holdout_baseline_error_rate": round(base_error, 3)})
    if base_error <= 0 or error > .95 * base_error:
        result["fit_readiness"] = "holdout_not_better"
        return result
    base, slope, speed_slope, startup = _fit(ordered)
    speeds = [row[0] * 3600 / row[3] for row in ordered]
    result.update({"mode": "fitted", "model_version": 2, "fit_readiness": "validated",
                   "base_rate": round(base, 3), "cold_slope": round(slope, 3),
                   "speed_slope": round(speed_slope, 3), "startup_kwh": round(startup, 3),
                   "min_speed_kmh": round(min(speeds), 2), "max_speed_kmh": round(max(speeds), 2),
                   "fast_distance_km": round(sum(row[0] for row, speed in zip(ordered, speeds)
                                                 if speed >= 80), 2)})
    return result
