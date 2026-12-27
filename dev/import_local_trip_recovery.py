#!/usr/bin/env python3
"""Import one original local trip as operator-selected evidence."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import sqlite3


PACKAGE = Path(__file__).resolve().parents[1] / "custom_components" / "sv_dashboard"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("backup", type=Path)
    args = parser.parse_args()
    if not args.archive.is_file() or args.archive.is_symlink():
        parser.error("Expected an existing SV evidence SQLite archive")

    evidence = runpy.run_path(str(PACKAGE / "evidence_archive.py"))
    repair = runpy.run_path(str(PACKAGE / "trip_repair.py"))
    document = json.loads(args.evidence.read_bytes())
    row = document.get("local_trip")
    if (
        not isinstance(row, dict)
        or not isinstance(row.get("id"), str)
        or not row["id"]
        or row.get("server_id") is not None
        or not repair["local_trip_backfill_quality"](row)[0]
    ):
        parser.error("Expected an eligible original local trip observation")
    record = evidence["encode"](evidence["TRIP_RECOVERY_KIND"], row["id"], row)

    archive_uri = args.archive.resolve().as_uri() + "?mode=rw"
    with sqlite3.connect(archive_uri, uri=True, timeout=5) as db:
        db.execute("PRAGMA busy_timeout=5000")
        existing = db.execute(
            "SELECT digest, payload FROM evidence WHERE kind=? AND identity=?", record[:2]
        ).fetchall()
        if existing == [record[2:]]:
            print("NO-OP: evidence already present")
            return
        if existing:
            parser.error("Conflicting operator evidence already exists")

        # Snapshot the database through SQLite so committed WAL pages are included.
        fd = os.open(args.backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.fchmod(fd, 0o600)
        os.close(fd)
        with sqlite3.connect(args.backup) as backup:
            db.backup(backup)
            if backup.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise RuntimeError("Backup integrity check failed")

        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            "SELECT 1 FROM evidence WHERE kind=? AND identity=?", record[:2]
        ).fetchone():
            raise RuntimeError("Operator evidence changed during backup; retry with a new backup")
        db.execute("INSERT INTO evidence VALUES (?, ?, ?, ?)", record)
        stored = db.execute(
            "SELECT digest, payload FROM evidence WHERE kind=? AND identity=?", record[:2]
        ).fetchone()
        if stored != record[2:] or hashlib.sha256(stored[1].encode()).hexdigest() != stored[0]:
            raise RuntimeError("Readback mismatch")

    print("PASS: verified evidence committed; backup created")


if __name__ == "__main__":
    main()
