#!/usr/bin/env python3
"""Vendor-Python test: create realistic LMDB namespaces, migrate, verify, preserve.

Run inside the RC2 chroot with /usr/bin/python3.7 (stock lmdb module).
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, "/usr/lib/sonicpad")
import legacy_moonraker_migration as mig


def enc_str(s):
    return b"s" + s.encode()


def enc_int(i):
    return b"q" + struct.pack("q", i)


def enc_json(obj):
    return json.dumps(obj, separators=(",", ":")).encode()


def build_fixture(folder, slot):
    import lmdb
    env = lmdb.open(str(folder), map_size=20 * 1024 * 1024, max_dbs=20)
    with env.begin(write=True) as txn:
        dbs = {}
        for ns in ("moonraker", "history", "job_history", "authorized_users",
                   "gcode_metadata", "webcams", "fluidd"):
            dbs[ns] = env.open_db(ns.encode(), txn)
        txn.put(b"database_version", enc_int(2), db=dbs["moonraker"])
        txn.put(b"database", enc_json({"last_config": "x", "format": 1}),
                db=dbs["moonraker"])
        txn.put(b"instance_id", enc_str("fixture-instance-%d" % slot),
                db=dbs["moonraker"])
        for i in range(3):
            txn.put(("job_%d" % i).encode(),
                    enc_json({"job_id": i, "filename": "part%d.gcode" % i,
                              "status": "completed", "total_duration": 123.5}),
                    db=dbs["history"])
        txn.put(b"totals", enc_json({"total_jobs": 3}), db=dbs["job_history"])
        txn.put(b"users", enc_json({"testuser": {"password": "x"}}),
                db=dbs["authorized_users"])
        txn.put(b"part0.gcode", enc_json({"thumbnails": [{"width": 32}],
                                           "filament_total": 42.5}),
                db=dbs["gcode_metadata"])
        txn.put(b"camera", enc_json({"enabled": True}), db=dbs["webcams"])
        txn.put(b"ui", enc_str("dark"), db=dbs["fluidd"])
    env.close()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/tmp/lmdb-migration-test")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args(argv)
    work = Path(args.work)
    if work.exists():
        shutil.rmtree(work)
    (work / ".moonraker_database.1").mkdir(parents=True)
    (work / ".moonraker_database.2").mkdir(parents=True)
    (work / ".moonraker_database.3").mkdir(parents=True)
    # Slot 1 uses .moonraker_database, slot 2 uses .moonraker_database.2, etc.
    # Build both legacy naming variants for coverage.
    (work / ".moonraker_database").rmdir() if (work / ".moonraker_database").exists() else None
    os.rename(str(work / ".moonraker_database.1"), str(work / ".moonraker_database"))
    for slot, folder in ((1, work / ".moonraker_database"),
                         (2, work / ".moonraker_database.2"),
                         (3, work / ".moonraker_database.3")):
        try:
            (folder / "data.mdb").unlink()
        except FileNotFoundError:
            pass
        build_fixture(folder, slot)
    before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in work.rglob("*") if p.is_file()}
    target = work / "modern"
    rc = subprocess.call([sys.executable, "/usr/lib/sonicpad/legacy_moonraker_migration.py",
                          "--udisk", str(work), "--moonraker-data", str(target),
                          "--state-dir", str(work / "state")])
    after = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in work.rglob("*") if p.is_file()
             and p.name in ("data.mdb", "lock.mdb")}
    unchanged = all(before[p] == after[p] for p in after)
    results = {}
    for slot in (1, 2, 3):
        db = target / ("slot%d" % slot) / "database/moonraker-sql.db"
        if not db.is_file():
            results[str(slot)] = {"migrated": False}
            continue
        conn = sqlite3.connect(str(db))
        try:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            counts = dict(conn.execute(
                "SELECT namespace, COUNT(*) FROM namespace_store GROUP BY namespace").fetchall())
            sample = conn.execute(
                "SELECT value FROM namespace_store WHERE namespace='moonraker' AND key='instance_id'"
            ).fetchone()[0]
            results[str(slot)] = {
                "migrated": True, "integrity": integrity,
                "counts": counts, "instance_id": sample[1:].decode(),
                "namespaces": sorted(counts),
            }
        finally:
            conn.close()
    # Second run must not overwrite target.
    rc2 = subprocess.call([sys.executable, "/usr/lib/sonicpad/legacy_moonraker_migration.py",
                           "--udisk", str(work), "--moonraker-data", str(target),
                           "--state-dir", str(work / "state")])
    ok = (rc == 0 and rc2 == 0 and unchanged and
          all(results[str(s)]["migrated"] and results[str(s)]["integrity"] == "ok" and
              results[str(s)]["counts"].get("history") == 3 and
              results[str(s)]["counts"].get("authorized_users") == 1 and
              results[str(s)]["counts"].get("gcode_metadata") == 1 and
              results[str(s)]["counts"].get("webcams") == 1
              for s in (1, 2, 3)))
    out = {"schema": "sonicpad-phase3d-lmdb-migration-test/1",
           "ok": ok, "migration_rc": rc, "second_run_rc": rc2,
           "originals_unchanged": unchanged, "slots": results,
           "time_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    print(json.dumps(out, indent=2, sort_keys=True))
    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
