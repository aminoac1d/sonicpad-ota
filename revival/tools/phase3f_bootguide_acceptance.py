#!/usr/bin/env python3
"""Generate the 50-model Phase 3F BootGuide acceptance matrix.

Runs offline checks against the generated stage: every claimed card asset is
copied into a disposable export root and verified by the same runtime guard,
every direct-flash asset is hash-checked, every config template path is checked
inside the selected rootfs, and every blocked model must fail closed.

No physical device, printer, USB or bootloader is touched.  The UI column
records the preserved catalog-driven model selection surface; original-UI
click-through and physical verification remain explicitly not run here.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO))
from mcu_builder.routing_proxy import bootguide_guard_decision, verify_bootguide_copy, _snapshot_tree  # noqa: E402

FW = "/usr/share/klipper-brain/printer_config/firmware/"


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def artifact_ok(stage_fw, rel, rec):
    p = stage_fw / rel
    if not p.is_file() or p.is_symlink():
        return False, "missing-or-symlink"
    if p.stat().st_size != rec.get("bytes"):
        return False, "size-mismatch"
    if sha(p) != rec.get("sha256"):
        return False, "hash-mismatch"
    return True, "hash-ok"


def copy_body(origin):
    return json.dumps({"method": "copy_file", "params": {
        "origin_file": origin, "target_path": "/mnt/exUDISK"}}).encode("utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", type=Path,
                    default=REPO / "artifacts/phase3f/bootguide-manifest.json")
    ap.add_argument("--catalog", type=Path,
                    default=REPO / "artifacts/phase3f/bootguide-catalog.json")
    ap.add_argument("--stage", type=Path, default=Path("/root/phase3f-build/bootguide-stage"))
    ap.add_argument("--rootfs", type=Path,
                    help="optional extracted rootfs used to check config template paths")
    ap.add_argument("--evidence", type=Path,
                    default=REPO / "artifacts/phase3f/bootguide-acceptance.json")
    ap.add_argument("--markdown", type=Path,
                    default=REPO / "docs/PHASE3F_BOOTGUIDE_MATRIX.md")
    args = ap.parse_args(argv)
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    by_id = {m["catalog_id"]: m for m in manifest["models"]}
    entries = {e["id"]: e for e in catalog["entries"]}
    stage_fw = args.stage / "firmware"
    rows = []
    failures = []
    counts = {"card_generated": 0, "card_blocked": 0, "direct_generated": 0,
              "direct_blocked": 0, "serial_generated": 0, "serial_blocked": 0,
              "config_paths_checked": 0, "copy_verified": 0}
    for eid in sorted(entries):
        e, m = entries[eid], by_id[eid]
        row = {
            "id": eid, "group": e["group"], "printer_model": e["printer_model"],
            "chip_model": e["chip_model"], "version": e.get("version"),
            "catalog_is_card": bool(e.get("is_card")), "catalog_is_line": bool(e.get("is_line")),
            "overall_status": m["overall_status"],
            "conditions": m.get("conditions") or [],
            "config_install": {"origin_file": e.get("origin_file"), "status": "path_preserved"},
            "card_firmware": m["card_firmware"],
            "serial_firmware": m["serial_firmware"],
            "direct_flash": m["direct_flash"],
            "ui_selection": "catalog-driven original UI model list (50 rows); original-UI click-through not rerun",
            "physical_verification": "not_run",
        }
        cf = m["card_firmware"]
        if cf["applicable"]:
            origin = cf["origin"]
            body = copy_body(origin)
            decision = bootguide_guard_decision(
                "/files", "", body, "application/json", str(args.manifest))
            if cf["status"] == "generated":
                counts["card_generated"] += 1
                if not decision or decision.get("error"):
                    failures.append({"id": eid, "check": "card_guard", "detail": (decision or {}).get("error")})
                else:
                    with tempfile.TemporaryDirectory() as tmp:
                        export = Path(tmp) / "exUDISK"
                        export.mkdir()
                        if cf.get("asset_kind") == "directory":
                            files = []
                            for name, rec in (cf.get("files") or {}).items():
                                src = stage_fw / cf["origin"][len(FW):] / name
                                ok, why = artifact_ok(stage_fw, cf["origin"][len(FW):] + "/" + name, rec)
                                if ok:
                                    shutil.copyfile(src, export / name)
                                    files.append((name, src))
                                else:
                                    failures.append({"id": eid, "check": "card_member_" + name, "detail": why})
                        else:
                            rel = cf["origin"][len(FW):]
                            ok, why = artifact_ok(stage_fw, rel, cf)
                            if ok:
                                shutil.copyfile(stage_fw / rel, export / Path(rel).name)
                            else:
                                failures.append({"id": eid, "check": "card_asset", "detail": why})
                        before = {}
                        decision["_before"] = before
                        err = verify_bootguide_copy(decision, str(export))
                        if err:
                            failures.append({"id": eid, "check": "card_copy_verify", "detail": err})
                        else:
                            counts["copy_verified"] += 1
                            row["card_copy_verification"] = "simulated copy + runtime hash verification passed"
            elif cf["status"].startswith("blocked"):
                counts["card_blocked"] += 1
                row["card_copy_verification"] = "blocked before vendor; no copy success"
                if not (decision and decision.get("error")):
                    failures.append({"id": eid, "check": "card_blocked_guard", "detail": "guard did not reject"})
            else:
                row["card_copy_verification"] = cf["status"]
        sf = m["serial_firmware"]
        if sf["applicable"]:
            if sf["status"] == "generated":
                counts["serial_generated"] += 1
                ok, why = artifact_ok(stage_fw, sf["origin"][len(FW):], sf)
                if not ok:
                    failures.append({"id": eid, "check": "serial_asset", "detail": why})
            elif sf["status"].startswith("blocked"):
                counts["serial_blocked"] += 1
                # The serial branch uses the same /files copy_file guard with a
                # firmware origin path; verify the decision is non-None/blocked.
                decision = bootguide_guard_decision(
                    "/files", "", copy_body(sf.get("origin") or (FW + "missing")),
                    "application/json", str(args.manifest))
                if not (decision and decision.get("error")):
                    failures.append({"id": eid, "check": "serial_blocked_guard", "detail": "guard did not reject"})
        df = m["direct_flash"]
        if df["applicable"]:
            usb = df.get("usb") or {}
            if df["status"] == "generated":
                counts["direct_generated"] += 1
                ok, why = artifact_ok(stage_fw, usb["origin"][len(FW):], usb)
                row["direct_flash_verification"] = "generated asset hash verified; runtime guard forwards only verified asset" if ok else why
                if not ok:
                    failures.append({"id": eid, "check": "direct_asset", "detail": why})
            elif df["status"].startswith("blocked"):
                counts["direct_blocked"] += 1
                row["direct_flash_verification"] = "blocked before direct flash"
        origin_file = e.get("origin_file") or ""
        row["config_install"]["status"] = "not_checked"
        if args.rootfs and origin_file.startswith("/"):
            p = args.rootfs / origin_file.lstrip("/")
            row["config_install"]["status"] = "present" if p.is_file() else "missing"
            counts["config_paths_checked"] += 1
            if not p.is_file():
                failures.append({"id": eid, "check": "config_template", "detail": origin_file})
        rows.append(row)

    evidence = {
        "schema": "sonicpad-phase3f-bootguide-acceptance/1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "scope": "offline catalogue/asset/runtime-guard acceptance; physical and original-UI click-through not run",
        "source": manifest.get("source"),
        "summary": {
            "models": len(rows), "status_counts": manifest["summary"]["status_counts"],
            "asset_files": manifest["summary"]["assets_files"],
            "directory_assets": manifest["summary"]["directory_assets"],
            "checks": counts, "failures": len(failures),
            "result": "pass" if not failures else "fail",
        },
        "checks": {
            "stage_used": "<work>/bootguide-stage",
            "rootfs_used": "<work>/final-extract" if args.rootfs else None,
            "firmware_hash_validation": "stage assets checked against manifest bytes/SHA-256",
            "card_copy_validation": "simulated vendor copy + verify_bootguide_copy actual-byte verification",
            "direct_flash_validation": "manifest-listed generated asset exists and hashes match; service unit tests cover forwarding and tamper refusal",
            "original_ui_click_through": "not_run",
            "physical_device_or_printer": "not_run",
        },
        "rows": rows,
        "failures": failures,
    }
    args.evidence.parent.mkdir(parents=True, exist_ok=True)
    args.evidence.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    md = [
        "# Phase 3F - BootGuide 50-model acceptance matrix",
        "",
        "Offline matrix generated from the sanitized 50-row catalog, the generated asset manifest and the runtime copy guard. "
        "No physical device, printer, USB or bootloader was touched. Original-UI click-through and physical verification remain `not_run`.",
        "",
        "| # | Group | Model | Chip / board evidence | Overall | Card / USB-SD | Direct flash | Build / artifact |",
        "|---:|---|---|---|---|---|---|---|",
    ]
    def short(s):
        return str(s or "").replace("|", "/").replace("\n", " ")
    for r in rows:
        cf = r["card_firmware"]
        df = r["direct_flash"]
        if cf["applicable"]:
            if cf["status"] == "generated":
                build = cf.get("build", "")
                art = ("dir " + cf["origin"].rsplit("/", 1)[-1]) if cf.get("asset_kind") == "directory" else cf.get("sha256", "")[:12]
                card = "generated" + (" (" + art + ")" if art else "")
            else:
                card = cf["status"]
        else:
            card = "n/a"
        if df["applicable"]:
            if df["status"] == "generated":
                direct = "generated (" + df["usb"].get("sha256", "")[:12] + ")"
            else:
                direct = df["status"]
        else:
            direct = "n/a"
        build_cell = ""
        if cf["applicable"] and cf["status"] == "generated":
            build_cell = cf.get("build", "")
        elif df["applicable"] and df["status"] == "generated":
            build_cell = df["usb"].get("build", "")
        if not build_cell:
            build_cell = "; ".join(r["conditions"])[:120]
        md.append("| %d | %s | %s | %s | %s | %s | %s | %s |" % (
            r["id"], short(r["group"]), short(r["printer_model"]), short(r["chip_model"]),
            r["overall_status"], short(card), short(direct), short(build_cell)))
    md += ["", "## Evidence", "",
           "- Manifest-based hash/size validation: `artifacts/phase3f/bootguide-manifest.json`.",
           "- Simulated copy guard: the same routing-proxy decision and actual-byte verifier used at runtime.",
           "- Blocked rows (20, 32, 35) fail closed before vendor copy/direct flash; no stale legacy fallback.",
           "- Physical device, printer MCU, USB write and original-UI click-through are not claimed."]
    args.markdown.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps({"evidence": str(args.evidence), "markdown": str(args.markdown),
                      "summary": evidence["summary"], "failures": failures[:10]}, sort_keys=True))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
