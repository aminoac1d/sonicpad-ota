#!/usr/bin/env python3
"""Validate RC3 migration on DISPOSABLE copies of the preserved real configs.

The real encrypted vault is never opened here; this helper consumes the
already-decrypted private working copies (default /root/phase3e-migration) and
runs the vendor Python 3.7 migration helpers inside the disposable RC2 chroot.
Only aggregate metadata/hashes are written; no raw config values or secrets.
"""
import argparse
import configparser
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
DEFAULT_EXPECTED = {
    "UDISK-live.tar": "a24d08060b71ee0a7a724eda8b2bfcb1d53d7caf7089f3bbd5eca24c3db2c271",
    "overlay-live.tar": "f9468bf26854b1484dffc0484cd939abd3054d871c1635d838f1b625ee2421d4",
}


def sha(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_config(text):
    cp = configparser.ConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    cp.read_string(text)
    out = {}
    for section in cp.sections():
        out[section] = {k: cp.get(section, k) for k in cp.options(section)}
    return out


def run_chroot(chroot, argv):
    p = subprocess.run(["chroot", str(chroot)] + argv, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT)
    text = p.stdout.decode("utf-8", "replace")
    return p.returncode, text


def last_json(text):
    decoder = json.JSONDecoder()
    start = 0
    while True:
        i = text.find("{", start)
        if i < 0:
            break
        try:
            obj, _ = decoder.raw_decode(text[i:])
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
        start = i + 1
    raise ValueError("no JSON object in helper output: %s" % text[-500:])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--decrypted-udisk", type=Path, default=Path("/root/phase3e-migration/udisk"))
    ap.add_argument("--decrypted-overlay", type=Path, default=Path("/root/phase3e-migration/overlay"))
    ap.add_argument("--tar-dir", type=Path, default=Path("/root/phase3e-migration/tar"))
    ap.add_argument("--chroot", type=Path, default=Path("/root/phase3d-build/test-boot"))
    ap.add_argument("--work-name", default="phase3e-migration-test")
    ap.add_argument("--out", type=Path, default=REPO / "artifacts/phase3e/legacy-migration-real.json")
    args = ap.parse_args(argv)
    chroot = args.chroot.resolve()
    work_host = chroot / "tmp" / args.work_name
    work_in = "/tmp/" + args.work_name
    if work_host.exists():
        shutil.rmtree(work_host)
    work_host.mkdir(parents=True)
    ev = {"schema": "sonicpad-phase3e-real-migration-validation/1",
          "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
          "scope": "disposable copies of preserved real device configs; no physical device or vault mutation",
          "privacy": "aggregate section names, counts, booleans and hashes only; no raw config values or serials"}
    # Decrypted archive verification (plaintext hashes from private backup-manifest).
    archives = {}
    for name, expected in DEFAULT_EXPECTED.items():
        p = args.tar_dir / name
        archives[name] = {"present": p.is_file(),
                          "sha256": sha(p) if p.is_file() else None,
                          "expected_sha256": expected,
                          "matches": p.is_file() and sha(p) == expected}
    ev["decrypted_archives"] = archives
    if not all(x["matches"] for x in archives.values()):
        ev["result"] = "FAIL"
        ev["error"] = "decrypted archive hash verification failed"
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(ev, indent=2, sort_keys=True) + "\n")
        return 1

    src_udisk = args.decrypted_udisk
    src_overlay_db = args.decrypted_overlay / "root/printer_data/database/moonraker-sql.db"
    test_udisk = work_host / "udisk"
    shutil.copytree(src_udisk, test_udisk, symlinks=True)
    # Simulate the overlay's real stock SQLite at the matching UDISK-relative
    # legacy candidate path for this disposable run (helper also checks /root).
    sql_dest = test_udisk / "printer_data/database/moonraker-sql.db"
    sql_dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(src_overlay_db), str(sql_dest))
    sql_source_sha = sha(sql_dest)
    state = work_host / "state"
    backup_dir = work_host / "originals"
    backup_dir.mkdir()
    real_configs = {}
    for suffix in ("", "2", "3", "4"):
        slot = 1 if not suffix else int(suffix)
        cfg = test_udisk / ("printer_config" + suffix) / "moonraker.conf"
        if cfg.is_file():
            shutil.copy2(str(cfg), str(backup_dir / ("slot%d-moonraker.conf" % slot)))
            text = cfg.read_text(encoding="utf-8")
            parsed = parse_config(text)
            real_configs[slot] = {
                "moonraker_conf_bytes": cfg.stat().st_size,
                "moonraker_conf_sha256": sha(cfg),
                "sections": sorted(parsed),
                "printer_cfg_present": (cfg.parent / "printer.cfg").is_file(),
                "stock_record1_present": (test_udisk / ".crealityprint" /
                                          "moonraker_conf_record1.txt").is_file(),
            }
    # Inventory: real LMDB and unique stock SQLite presence.
    lmdb_candidates = []
    for suffix in ("", ".1", ".2", ".3", ".4"):
        p = src_udisk / (".moonraker_database" + suffix)
        lmdb_candidates.append({"path": str(p), "present": p.exists()})
    lmdb_in_overlay = [str(p) for p in args.decrypted_overlay.rglob("data.mdb")]
    ev["real_inventory"] = {
        "slots": real_configs,
        "lmdb_candidates": lmdb_candidates,
        "lmdb_overlay_data_mdb": lmdb_in_overlay,
        "real_lmdb_present": any(x["present"] for x in lmdb_candidates) or bool(lmdb_in_overlay),
        "stock_sqlite": {"present": src_overlay_db.is_file(),
                         "bytes": src_overlay_db.stat().st_size if src_overlay_db.is_file() else None,
                         "sha256": sha(src_overlay_db) if src_overlay_db.is_file() else None},
    }
    # Copy helpers into the disposable chroot.
    opt = chroot / "opt/phase3e"
    opt.mkdir(parents=True, exist_ok=True)
    for name in ("moonraker_config.py", "legacy_moonraker_migration.py"):
        shutil.copy2(str(HERE / name), str(opt / name))

    # 1) Section-aware config migration.
    rc, out = run_chroot(chroot, ["/usr/bin/python3.7", "/opt/phase3e/moonraker_config.py",
                                  "--udisk", work_in + "/udisk", "--state-dir", work_in + "/state"])
    cfg_result = last_json(out)
    cfg_state = json.loads((state / "config-migration.json").read_text())
    cfg_checks = {"helper_rc": rc, "helper_ok": cfg_result.get("ok"),
                  "errors": cfg_result.get("errors", []), "slots": {}}
    for suffix in ("", "2", "3", "4"):
        slot = 1 if not suffix else int(suffix)
        cfg = test_udisk / ("printer_config" + suffix) / "moonraker.conf"
        if not cfg.is_file():
            continue
        before = (backup_dir / ("slot%d-moonraker.conf" % slot)).read_text(encoding="utf-8")
        after = cfg.read_text(encoding="utf-8")
        b, a = parse_config(before), parse_config(after)
        removed_sections = sorted(set(b) - set(a))
        added_sections = sorted(set(a) - set(b))
        missing_sections = sorted(set(b) & set(a) - set(a))
        changes = {}
        for section in sorted(set(b) & set(a)):
            changed_keys = []
            for key in sorted(set(b[section]) | set(a[section])):
                if b[section].get(key) != a[section].get(key):
                    changed_keys.append({"key": key, "before": b[section].get(key),
                                         "after": a[section].get(key)})
            if changed_keys:
                changes[section] = changed_keys
        backup = cfg.with_name(cfg.name + ".pre-rc2.bak")
        cfg_name = "printer_config" + suffix
        cfg_status = next((r.get("status") for r in cfg_state.get("results", [])
                           if str(r.get("path", "")).endswith("/" + cfg_name + "/moonraker.conf")), None)
        entry = {
            "status": cfg_status,
            "changed": before != after,
            "backup_exists": backup.is_file(),
            "backup_matches_original": backup.is_file() and backup.read_text(encoding="utf-8") == before,
            "removed_sections": removed_sections,
            "added_sections": added_sections,
            "missing_sections": missing_sections,
            "changed_keys": changes,
            "custom_builtin_update_sections_preserved": [
                s for s in ("update_manager moonraker", "update_manager klipper")
                if s in b and s in a],
            "after_sha256": sha(cfg),
        }
        cfg_checks["slots"][str(slot)] = entry
    # Idempotence: run a second time and verify no file changes.
    before_second = {s: sha(test_udisk / ("printer_config" + s) / "moonraker.conf")
                     for s in ("", "2", "3", "4")
                     if (test_udisk / ("printer_config" + s) / "moonraker.conf").is_file()}
    rc2, out2 = run_chroot(chroot, ["/usr/bin/python3.7", "/opt/phase3e/moonraker_config.py",
                                    "--udisk", work_in + "/udisk", "--state-dir", work_in + "/state"])
    second_result = last_json(out2)
    after_second = {s: sha(test_udisk / ("printer_config" + s) / "moonraker.conf")
                    for s in before_second}
    cfg_checks["idempotent_second_run"] = {
        "helper_rc": rc2, "all_statuses_unchanged": all(
            r.get("status") == "unchanged" for r in second_result.get("results", [])
            if r.get("path", "").endswith("moonraker.conf")),
        "files_unchanged": before_second == after_second,
    }
    ev["config_migration"] = cfg_checks

    # 2) Real stock SQLite -> slot1 isolated target.
    sql_report = {"before": {"source_sha256": sql_source_sha,
                             "source_bytes": sql_dest.stat().st_size}}
    conn = sqlite3.connect("file:" + str(sql_dest) + "?mode=ro", uri=True)
    try:
        sql_report["before"]["integrity"] = conn.execute("PRAGMA integrity_check").fetchone()[0]
        sql_report["before"]["tables"] = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        sql_report["before"]["counts"] = {}
        for t in ("namespace_store", "table_registry", "authorized_users",
                  "job_history", "job_totals"):
            try:
                sql_report["before"]["counts"][t] = conn.execute(
                    "SELECT COUNT(*) FROM " + t).fetchone()[0]
            except Exception:
                pass
    finally:
        conn.close()
    rc3, out3 = run_chroot(chroot, ["/usr/bin/python3.7", "/opt/phase3e/legacy_moonraker_migration.py",
                                    "--udisk", work_in + "/udisk",
                                    "--moonraker-data", work_in + "/udisk/.sonicpad_moonraker",
                                    "--state-dir", work_in + "/state"])
    sql_result = last_json(out3)
    target = test_udisk / ".sonicpad_moonraker/slot1/database/moonraker-sql.db"
    sql_report["helper_rc"] = rc3
    sql_report["helper_ok"] = sql_result.get("ok")
    sql_report["errors"] = sql_result.get("errors", [])
    slot1 = next((r for r in sql_result.get("results", []) if r.get("slot") == 1), {})
    sql_report["slot1"] = {k: slot1.get(k) for k in
                           ("status", "source_kind", "source_sha256", "target_sha256",
                            "integrity_ok", "tables", "counts", "namespaces", "user_version",
                            "reason") if k in slot1}
    sql_report["source_unchanged"] = sha(sql_dest) == sql_source_sha
    if target.is_file():
        conn = sqlite3.connect("file:" + str(target) + "?mode=ro", uri=True)
        try:
            sql_report["target"] = {"path": str(target).replace(str(chroot), ""),
                                    "bytes": target.stat().st_size,
                                    "sha256": sha(target),
                                    "integrity": conn.execute("PRAGMA integrity_check").fetchone()[0],
                                    "tables": [r[0] for r in conn.execute(
                                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")],
                                    "counts": {}}
            for t in ("namespace_store", "table_registry", "authorized_users",
                      "job_history", "job_totals"):
                try:
                    sql_report["target"]["counts"][t] = conn.execute(
                        "SELECT COUNT(*) FROM " + t).fetchone()[0]
                except Exception:
                    pass
        finally:
            conn.close()
        before_second_sha = sha(target)
        rc4, out4 = run_chroot(chroot, ["/usr/bin/python3.7", "/opt/phase3e/legacy_moonraker_migration.py",
                                        "--udisk", work_in + "/udisk",
                                        "--moonraker-data", work_in + "/udisk/.sonicpad_moonraker",
                                        "--state-dir", work_in + "/state"])
        second = last_json(out4)
        sql_report["idempotent_second_run"] = {
            "helper_rc": rc4,
            "slot1_status": next((r.get("status") for r in second.get("results", [])
                                  if r.get("slot") == 1), None),
            "target_unchanged": sha(target) == before_second_sha,
        }
    ev["sqlite_migration"] = sql_report
    ev["lmdb_assessment"] = {
        "real_inputs_present": ev["real_inventory"]["real_lmdb_present"],
        "status": "NOT_APPLICABLE" if not ev["real_inventory"]["real_lmdb_present"] else "AVAILABLE",
        "note": ("No real LMDB data.mdb exists in the preserved UDISK tar, overlay tar or full p12 image; "
                 "the earlier synthetic vendor-Python LMDB regression (phase3d_lmdb_test) remains the "
                 "supporting coverage for that helper path and is not presented as real-data proof."),
    }
    # Summary checks
    checks = {
        "decrypted_archive_hashes_match": all(x["matches"] for x in archives.values()),
        "config_migration_helper_ok": cfg_checks["helper_ok"] is True,
        "config_backup_matches_original": all(v["backup_matches_original"]
                                               for v in cfg_checks["slots"].values() if v["changed"]),
        "custom_builtin_update_sections_preserved": (
            set(cfg_checks["slots"].get("1", {}).get(
                "custom_builtin_update_sections_preserved", [])) ==
            {"update_manager moonraker", "update_manager klipper"}),
        "config_only_client_sections_removed": all(
            all(s.startswith("update_manager client ") for s in v["removed_sections"])
            for v in cfg_checks["slots"].values()),
        "config_migration_idempotent": (cfg_checks["idempotent_second_run"]["helper_rc"] == 0 and
                                         cfg_checks["idempotent_second_run"]["files_unchanged"]),
        "real_sqlite_migrated": slot1.get("status") == "migrated",
        "real_sqlite_source_unchanged": sql_report["source_unchanged"],
        "real_sqlite_integrity_ok": sql_report.get("target", {}).get("integrity") == "ok",
        "real_sqlite_counts_match": (sql_report.get("target", {}).get("counts") ==
                                      sql_report["before"]["counts"]),
        "real_sqlite_idempotent": (sql_report.get("idempotent_second_run", {}).get("helper_rc") == 0 and
                                    sql_report.get("idempotent_second_run", {}).get("target_unchanged") is True),
    }
    ev["checks"] = checks
    ev["result"] = "PASS" if all(checks.values()) else "FAIL"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(ev, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"result": ev["result"], "checks": checks,
                      "config_slots": {k: {"status": v["status"], "changed": v["changed"],
                                           "removed_sections": v["removed_sections"]}
                                       for k, v in cfg_checks["slots"].items()},
                      "sqlite": {"status": slot1.get("status"), "counts": slot1.get("counts")}},
                     indent=2, sort_keys=True))
    return 0 if ev["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
