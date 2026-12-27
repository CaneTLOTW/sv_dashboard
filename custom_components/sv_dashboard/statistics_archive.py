"""Compact, versioned statistics inputs in the existing per-vehicle SQLite journal.

The raw trip/curve Stores remain authoritative. Facts contain only calculation
inputs, never raw API payloads, locations, credentials or executable settings.
The snapshot pointer is committed atomically with immutable evidence revisions.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

from .evidence_archive import encode, open_journal
from .monthly_statistics import celsius, eligible_trip, instant, interval_key, number, trip_interval

_DATASETS = {"server", "local"}
_TRIP_NUMBERS = ("distance_km", "energy_kwh", "soc_start", "soc_end", "capacity_kwh")
_TRIP_SOURCES = ("energy_source", "capacity_source")


def _reader(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("invalid statistics archive path")
    db = sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=30)
    db.execute("PRAGMA query_only=ON")
    return db


def _dataset(dataset):
    if dataset not in _DATASETS:
        raise ValueError("invalid statistics dataset")
    return "statistics_snapshot:" + dataset


def merge_observations(*groups):
    """Same-time conflicting revisions are unknown, not an arbitrary winner."""
    values = {}
    for observations in groups:
        for stamp, value in observations:
            at = instant(stamp)
            if at is None:
                continue
            value = number(value)
            if at in values and values[at] != value:
                values[at] = None
            else:
                values[at] = value
    return sorted(values.items())


def read_statistics_observations(path, entity, signal, start, end):
    """Read only one mapped sensor and the requested observation-time interval.

    The evidence primary key (kind, identity, digest) supports this range read.
    Never use a future capacity or extend a stale temperature observation.
    """
    if signal not in {"temperature", "battery_capacity"}:
        raise ValueError("unsupported statistics signal")
    if not entity:
        return []
    start, end = instant(start), instant(end)
    if start is None or end is None or start > end:
        return []
    prefix = entity + "|"
    observations = []
    with closing(_reader(path)) as db:
        for identity, fingerprint, payload in db.execute(
            "SELECT identity, digest, payload FROM evidence "
            "WHERE kind='telemetry' AND identity>=? AND identity<=?",
            (prefix + start.isoformat(), prefix + end.isoformat()),
        ):
            row = json.loads(payload)
            if row.get("entity_id") != entity or row.get("signal") != signal:
                continue
            at = instant(row.get("received_at"))
            if at is None or not start <= at <= end or identity != prefix + at.isoformat():
                continue
            if encode("telemetry", identity, row)[2] != fingerprint:
                raise ValueError("invalid telemetry evidence digest")
            unit = (row.get("attributes") or {}).get("unit_of_measurement")
            if signal == "temperature":
                value = celsius(row.get("value"), unit)
            else:
                value = number(row.get("value")) if unit == "kWh" else None
                if value is not None and not 0 < value <= 200:
                    value = None
            observations.append((at, value))
    return merge_observations(observations)


def read_local_trip_evidence(path, current):
    """Recover rolled-off live trip rows, without guessing revision order.

    Current metrics rows win for their own ID, even when invalid. For older
    journal-only IDs with multiple distinct revisions, fail closed. Existing
    local_range_trip_rows subsequently validates boundaries and overlaps.
    """
    live = {str(row["id"]): row for row in current or []
            if isinstance(row, dict) and row.get("id")}
    archived = {}
    ambiguous = set()
    with closing(_reader(path)) as db:
        for identity, fingerprint, payload in db.execute(
            "SELECT identity, digest, payload FROM evidence WHERE kind='local_trip'"
        ):
            if identity in live or identity in ambiguous:
                continue
            row = json.loads(payload)
            if str(row.get("id")) != identity or encode("local_trip", identity, row)[2] != fingerprint:
                raise ValueError("invalid local trip evidence")
            if identity in archived:
                archived.pop(identity)
                ambiguous.add(identity)
            else:
                archived[identity] = row
    return [*archived.values(), *live.values()]


def _private_id(value):
    return hashlib.sha256(str(value).encode()).hexdigest()


def _facts(dataset, trips, temperatures, charges):
    seen = set()
    for trip in trips:
        if not isinstance(trip, dict) or not eligible_trip(trip) or not (interval := trip_interval(trip)):
            continue
        key = interval_key(interval)
        identifier = _private_id(trip.get("id") or trip.get("server_id") or key)
        if identifier in seen:
            continue
        seen.add(identifier)
        row = {
            "id": identifier,
            "start_time": interval[0].isoformat(),
            "end_time": interval[1].isoformat(),
            "valid_for_statistics": True,
            "energy_estimated": trip.get("energy_estimated") is True,
            **{field: number(trip.get(field)) for field in _TRIP_NUMBERS},
        }
        for field in _TRIP_SOURCES:
            value = trip.get(field)
            if isinstance(value, str) and value.isascii() and len(value) <= 80:
                row[field] = value
        sample = temperatures.get(key, {})
        seconds, degrees = number(sample.get("seconds")), number(sample.get("degree_seconds"))
        duration = (interval[1] - interval[0]).total_seconds()
        if seconds is not None and 0 < seconds <= duration and degrees is not None and abs(degrees) <= 70 * seconds:
            row["temperature"] = {"seconds": seconds, "degree_seconds": degrees}
        yield encode("statistics_trip", dataset + "|" + identifier, row)
    # Only the observed charging boundaries needed by start-SOC correction.
    # Full charge curves have their own existing archive, not a second copy.
    seen.clear()
    for charge in charges or []:
        if not isinstance(charge, dict) or charge.get("quality") != "observed" or charge.get("active"):
            continue
        interval = trip_interval(charge)
        soc = number(charge.get("soc_end"))
        if not interval or soc is None or not 0 <= soc <= 100:
            continue
        identifier = _private_id(charge.get("id") or interval_key(interval) + "|" + str(soc))
        if identifier in seen:
            continue
        seen.add(identifier)
        row = {"quality": "observed", "start_time": interval[0].isoformat(),
               "end_time": interval[1].isoformat(), "soc_end": soc}
        yield encode("statistics_charge", dataset + "|" + identifier, row)


def write_statistics_snapshot(path, dataset, trips, temperatures, charges=None):
    """Atomically publish a complete derived-input cohort, retaining revisions.

    The caller may publish an empty cohort only when authoritative local
    evidence invalidates it. An empty upstream response alone is not deletion.
    """
    key = _dataset(dataset)
    facts = list(_facts(dataset, trips, temperatures, charges))
    refs = [list(row[:3]) for row in facts]
    manifest = json.dumps({"schema": 1, "refs": refs}, separators=(",", ":"), sort_keys=True)
    with closing(open_journal(path)) as db, db:
        db.executemany("INSERT OR IGNORE INTO evidence VALUES (?, ?, ?, ?)", facts)
        db.execute(
            "INSERT INTO metadata VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, manifest),
        )
    return sum(row[0] == "statistics_trip" for row in facts)


def read_statistics_snapshot(path, dataset):
    """Restore only the last committed cohort, never all historical revisions."""
    key = _dataset(dataset)
    trips, temperatures, charges = [], {}, []
    with closing(_reader(path)) as db:
        db.execute("BEGIN")
        result = db.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        if result is None:
            return None
        manifest = json.loads(result[0])
        if manifest.get("schema") != 1 or not isinstance(manifest.get("refs"), list):
            raise ValueError("invalid statistics manifest")
        seen = set()
        for ref in manifest["refs"]:
            if not isinstance(ref, list) or len(ref) != 3 or not all(isinstance(value, str) for value in ref):
                raise ValueError("invalid statistics reference")
            kind, identity, fingerprint = ref
            if kind not in {"statistics_trip", "statistics_charge"} or not identity.startswith(dataset + "|") or (kind, identity) in seen:
                raise ValueError("invalid statistics cohort")
            seen.add((kind, identity))
            result = db.execute("SELECT payload FROM evidence WHERE kind=? AND identity=? AND digest=?", ref).fetchone()
            if result is None:
                raise ValueError("missing statistics evidence")
            row = json.loads(result[0])
            if encode(kind, identity, row)[2] != fingerprint:
                raise ValueError("invalid statistics digest")
            interval = trip_interval(row)
            if interval is None:
                raise ValueError("invalid statistics interval")
            if kind == "statistics_trip":
                if not eligible_trip(row):
                    raise ValueError("invalid statistics trip")
                sample = row.pop("temperature", None)
                if sample is not None:
                    temperatures[interval_key(interval)] = sample
                trips.append(row)
            else:
                charges.append(row)
    return trips, temperatures, charges
