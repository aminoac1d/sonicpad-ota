#!/usr/bin/env python3
"""Safe, reversible migration of legacy Creality Moonraker data.

Runs with vendor Python 3.7, which carries the stock lmdb module. For each
printer slot, a read-only copy of the stock LMDB folder is converted into the
modern Moonraker SQLite schema in the slot's isolated data directory. The
original /mnt/UDISK/.moonraker_database* directories are never modified and
remain the rollback source.

The preserved custom V1.11.04 device snapshot had no LMDB data at all; its
only real history store was a SQLite database at
/root/printer_data/database/moonraker-sql.db. That case is handled by copying
and integrity-checking that database into the per-slot layout without touching
the original. LMDB remains supported for installations that actually use it.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import struct
import sys
import tempfile
import time

NAMESPACE_TABLE = "namespace_store"
REGISTRATION_TABLE = "table_registry"
SQL_DB_FILENAME = "moonraker-sql.db"
NAMESPACE_PROTO = """namespace_store (
    namespace TEXT NOT NULL,
    key TEXT NOT NULL,
    value record NOT NULL,
    PRIMARY KEY (namespace, key)
)"""
REG_PROTO = """table_registry (
    name TEXT NOT NULL PRIMARY KEY,
    prototype TEXT NOT NULL,
    version INT
)"""


def now_utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def sha256_file(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def decode_record(value):
    if not value:
        raise ValueError("empty record")
    fmt = value[0]
    if fmt == ord("q"):
        return struct.unpack("q", value[1:9])[0]
    if fmt == ord("d"):
        return struct.unpack("d", value[1:9])[0]
    if fmt == ord("?"):
        return struct.unpack("?", value[1:2])[0]
    if fmt == ord("s"):
        return bytes(value[1:]).decode("utf-8")
    if fmt in (ord("["), ord("{")):
        return json.loads(bytes(value).decode("utf-8"))
    if fmt == 0:
        return None
    raise ValueError("unknown record prefix %r" % fmt)


def encode_record(value):
    if value is None:
        return b"\x00"
    if isinstance(value, bool):
        return b"?" + struct.pack("?", value)
    if isinstance(value, int):
        return b"q" + struct.pack("q", value)
    if isinstance(value, float):
        return b"d" + struct.pack("d", value)
    if isinstance(value, str):
        return b"s" + value.encode("utf-8")
    if isinstance(value, (list, dict)):
        return json.dumps(value, separators=(",", ":")).encode("utf-8")
    raise TypeError("unsupported record type %s" % type(value).__name__)


def yield_lmdb_entries(db_folder):
    try:
        import lmdb
    except ImportError as e:
        raise RuntimeError("vendor lmdb module missing: %s" % e)
    env = lmdb.open(str(db_folder), readonly=True, lock=False, max_dbs=100)
    try:
        with env.begin(buffers=True) as txn:
            namespaces = []
            with txn.cursor() as cursor:
                remaining = cursor.first()
                while remaining:
                    key = bytes(cursor.key())
                    if key:
                        try:
                            name = key.decode("utf-8")
                            db = env.open_db(key, txn)
                        except Exception:
                            remaining = cursor.next()
                            continue
                        namespaces.append((name, db))
                    remaining = cursor.next()
            for ns, db in namespaces:
                with txn.cursor(db=db) as cursor:
                    remaining = cursor.first()
                    while remaining:
                        key_buf = cursor.key()
                        try:
                            decoded_key = bytes(key_buf).decode("utf-8")
                            value = bytes(cursor.value())
                        except Exception:
                            decoded_key = ""
                            value = b""
                        remaining = cursor.next()
                        if not decoded_key or not value:
                            continue
                        if ns == "moonraker" and decoded_key == "database":
                            try:
                                db_info = decode_record(value)
                            except Exception:
                                db_info = None
                            if isinstance(db_info, dict):
                                for db_key, db_val in db_info.items():
                                    yield ("database", str(db_key), encode_record(db_val))
                                continue
                        elif ns == "moonraker" and decoded_key == "database_version":
                            yield ("database", decoded_key, value)
                            continue
                        yield (ns, decoded_key, value)
    finally:
        env.close()


def migrate_slot(source, target_data_root, slot):
    target_data = Path(target_data_root) / ("slot%d" % slot)
    target_db_dir = target_data / "database"
    target_db = target_db_dir / SQL_DB_FILENAME
    summary = {
        "slot": slot,
        "source": str(source),
        "target": str(target_db),
        "status": "skipped",
        "entries": 0,
        "namespaces": [],
    }
    if not Path(source).is_dir():
        summary["reason"] = "legacy source absent"
        return summary
    data_mdb = Path(source) / "data.mdb"
    if not data_mdb.is_file():
        summary["reason"] = "legacy source has no data.mdb"
        return summary
    summary["source_data_sha256"] = sha256_file(data_mdb)
    summary["source_data_bytes"] = data_mdb.stat().st_size
    if target_db.exists():
        summary["status"] = "already-migrated"
        summary["reason"] = "target SQLite database exists"
        return summary
    target_db_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(target_data),
                                      prefix=".legacy-lmdb-") as temp:
        temp = Path(temp)
        for name in ("data.mdb", "lock.mdb"):
            p = Path(source) / name
            if p.is_file():
                shutil.copy2(str(p), str(temp / name))
        entries = list(yield_lmdb_entries(temp))
    temp_db = target_db_dir / (SQL_DB_FILENAME + ".tmp")
    if temp_db.exists():
        temp_db.unlink()
    conn = sqlite3.connect(str(temp_db))
    try:
        with conn:
            conn.execute("CREATE TABLE " + NAMESPACE_PROTO)
            conn.execute("CREATE TABLE " + REG_PROTO)
            conn.execute(
                "INSERT INTO %s VALUES(?, ?, ?)" % REGISTRATION_TABLE,
                (NAMESPACE_TABLE, NAMESPACE_PROTO, 1))
            conn.executemany(
                "INSERT INTO %s VALUES(?, ?, ?)" % NAMESPACE_TABLE, entries)
        check = conn.execute("PRAGMA integrity_check").fetchone()
        if not check or check[0] != "ok":
            raise RuntimeError("SQLite integrity check failed: %r" % (check,))
        count = conn.execute(
            "SELECT COUNT(*) FROM %s" % NAMESPACE_TABLE).fetchone()[0]
        namespaces = [row[0] for row in conn.execute(
            "SELECT DISTINCT namespace FROM %s ORDER BY namespace" %
            NAMESPACE_TABLE).fetchall()]
    finally:
        conn.close()
    if count != len(entries):
        raise RuntimeError("row count mismatch: %d != %d" % (count, len(entries)))
    os.replace(str(temp_db), str(target_db))
    summary.update({
        "status": "migrated",
        "entries": count,
        "namespaces": namespaces,
        "target_sha256": sha256_file(target_db),
    })
    marker = target_data / "legacy-migration.json"
    marker.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    return summary


def find_legacy_sqlite(slot, udisk):
    """Return the first existing known-stock SQLite database for a slot."""
    suffix = "" if slot == 1 else str(slot)
    candidates = [
        Path(udisk) / ("printer_data" + suffix) / "database" / SQL_DB_FILENAME,
        Path("/root") / ("printer_data" + suffix) / "database" / SQL_DB_FILENAME,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _sqlite_counts(conn):
    """Return only non-sensitive aggregate metadata from a Moonraker DB."""
    tables = [row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
    counts = {}
    for name in ("namespace_store", "table_registry", "authorized_users",
                 "job_history", "job_totals", "gcode_metadata", "webcams"):
        if name in tables:
            counts[name] = conn.execute(
                "SELECT COUNT(*) FROM %s" % name).fetchone()[0]
    namespaces = []
    if "namespace_store" in tables:
        namespaces = [row[0] for row in conn.execute(
            "SELECT DISTINCT namespace FROM namespace_store ORDER BY namespace"
        ).fetchall()]
    return {"tables": tables, "counts": counts, "namespaces": namespaces}


def migrate_sqlite_slot(source_db, target_data_root, slot):
    """Copy a real legacy stock SQLite database into the isolated slot.

    Uses SQLite's backup API on a private copy (including any WAL sidecars)
    so the original is strictly read-only. Target creation is atomic and is
    skipped if a slot database already exists.
    """
    source_db = Path(source_db)
    target_data = Path(target_data_root) / ("slot%d" % slot)
    target_db_dir = target_data / "database"
    target_db = target_db_dir / SQL_DB_FILENAME
    summary = {
        "slot": slot,
        "source_kind": "sqlite",
        "source": str(source_db),
        "target": str(target_db),
        "status": "skipped",
    }
    if not source_db.is_file():
        summary["reason"] = "legacy SQLite source absent"
        return summary
    summary["source_sha256"] = sha256_file(source_db)
    summary["source_bytes"] = source_db.stat().st_size
    sidecars = [suffix for suffix in ("-wal", "-shm")
                if Path(str(source_db) + suffix).is_file()]
    summary["source_sidecars"] = sidecars
    if target_db.exists():
        summary["status"] = "already-migrated"
        summary["reason"] = "target SQLite database exists"
        return summary
    target_db_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(target_data),
                                      prefix=".legacy-sqlite-") as temp:
        temp = Path(temp)
        copy_db = temp / "source.db"
        shutil.copy2(str(source_db), str(copy_db))
        for suffix in sidecars:
            shutil.copy2(str(source_db) + suffix, str(copy_db) + suffix)
        temp_db = temp / "target.db"
        src_conn = sqlite3.connect(str(copy_db))
        try:
            check = src_conn.execute("PRAGMA integrity_check").fetchone()
            if not check or check[0] != "ok":
                raise RuntimeError("legacy SQLite integrity check failed: %r" % (check,))
            source_user_version = src_conn.execute("PRAGMA user_version").fetchone()[0]
            info = _sqlite_counts(src_conn)
            dst_conn = sqlite3.connect(str(temp_db))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        finally:
            src_conn.close()
        check_conn = sqlite3.connect(str(temp_db))
        try:
            target_check = check_conn.execute("PRAGMA integrity_check").fetchone()
            if not target_check or target_check[0] != "ok":
                raise RuntimeError("copied SQLite integrity check failed: %r" % (target_check,))
            target_info = _sqlite_counts(check_conn)
            target_user_version = check_conn.execute("PRAGMA user_version").fetchone()[0]
        finally:
            check_conn.close()
        if target_info != info or target_user_version != source_user_version:
            raise RuntimeError("SQLite copy metadata mismatch after backup")
        os.replace(str(temp_db), str(target_db))
    if sha256_file(source_db) != summary["source_sha256"]:
        raise RuntimeError("legacy SQLite source changed during read-only migration")
    summary.update({
        "status": "migrated",
        "integrity_ok": True,
        "user_version": source_user_version,
        "target_sha256": sha256_file(target_db),
        "target_bytes": target_db.stat().st_size,
        "tables": info["tables"],
        "counts": info["counts"],
        "namespaces": info["namespaces"],
    })
    marker = target_data / "legacy-migration.json"
    marker.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--udisk", default="/mnt/UDISK")
    ap.add_argument("--moonraker-data", default="/mnt/UDISK/.sonicpad_moonraker")
    ap.add_argument("--state-dir", default="/mnt/UDISK/sonicpad/state")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    udisk = Path(args.udisk)
    target_root = Path(args.moonraker_data)
    results = []
    errors = []
    source_map = {
        1: [udisk / ".moonraker_database", udisk / ".moonraker_database.1"],
        2: [udisk / ".moonraker_database.2"],
        3: [udisk / ".moonraker_database.3"],
        4: [udisk / ".moonraker_database.4"],
    }
    for slot in range(1, 5):
        sources = [p for p in source_map[slot] if p.is_dir()]
        if not sources:
            sqlite_source = find_legacy_sqlite(slot, udisk)
            if sqlite_source is None:
                results.append({"slot": slot, "status": "skipped",
                                "reason": "legacy source absent"})
                continue
            try:
                if args.dry_run:
                    results.append({"slot": slot, "status": "dry-run",
                                    "source_kind": "sqlite",
                                    "source": str(sqlite_source)})
                else:
                    results.append(migrate_sqlite_slot(sqlite_source, target_root,
                                                       slot))
            except Exception as e:
                errors.append("slot %d sqlite: %s: %s" % (slot, type(e).__name__, e))
                results.append({"slot": slot, "status": "error",
                                "source_kind": "sqlite",
                                "source": str(sqlite_source),
                                "error": "%s: %s" % (type(e).__name__, e)})
            continue
        try:
            if args.dry_run:
                results.append({"slot": slot, "status": "dry-run",
                                "source": str(sources[0])})
            else:
                results.append(migrate_slot(sources[0], target_root, slot))
        except Exception as e:
            errors.append("slot %d: %s: %s" % (slot, type(e).__name__, e))
            results.append({"slot": slot, "status": "error",
                            "source": str(sources[0]),
                            "error": "%s: %s" % (type(e).__name__, e)})
    state_dir = Path(args.state_dir)
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "legacy-db-migration.json").write_text(
            json.dumps({"schema": "sonicpad-legacy-db-migration/1",
                        "time_utc": now_utc(), "results": results,
                        "errors": errors}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
    except Exception as e:
        errors.append("write state: %s" % e)
    print(json.dumps({"ok": not errors, "results": results,
                      "errors": errors}, indent=2, sort_keys=True))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
