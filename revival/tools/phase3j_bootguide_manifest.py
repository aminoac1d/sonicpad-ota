#!/usr/bin/env python3
"""Build the universal BootGuide compatibility manifest (offline, build-time).

Inputs are the stock config directory, the 50-row BootGuide catalog and a
recorded real-Klipper-v0.14 validation map.  Every one of the 62 bundled
presets and every one of the 50 catalog models receives an explicit status;
nothing is silently dropped.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3j_bootguide_compat as compat  # noqa: E402

MIGRATIONS = {
    "printer-CrM4-401.cfg": [{
        "kind": "output_pin_static_value",
        "params": {"section": "output_pin power", "value": "1", "shutdown_value": "1"},
        "reason": "Klipper v0.14 removed [output_pin] static_value; preserve startup value 1 and make shutdown state explicit.",
    }],
    "printer-Ender5plus-AVR2560.cfg": [{
        "kind": "max_accel_to_decel",
        "params": {"minimum_cruise_ratio": "0.0"},
        "reason": "max_accel_to_decel removed; minimum_cruise_ratio = 1 - 7000/7000 = 0.0.",
    }],
    "printer-Flsun-Q5-407.cfg": [
        {
            "kind": "max_accel_to_decel",
            "params": {"minimum_cruise_ratio": "0.3333333333333333"},
            "reason": "max_accel_to_decel removed; minimum_cruise_ratio = 1 - 2000/3000.",
        },
        {
            "kind": "flsun_save_config_alias",
            "params": {},
            "reason": "Vendor-only CX_SAVE_CONFIG is not present in pinned v0.14; its save-config calibration hook maps to standard SAVE_CONFIG.",
        },
    ],
    "printer-Flsun-SR-407.cfg": [
        {
            "kind": "max_accel_to_decel",
            "params": {"minimum_cruise_ratio": "0.5"},
            "reason": "max_accel_to_decel removed; minimum_cruise_ratio = 1 - 2000/4000.",
        },
        {
            "kind": "flsun_save_config_alias",
            "params": {},
            "reason": "Vendor-only CX_SAVE_CONFIG is not present in pinned v0.14; its save-config calibration hook maps to standard SAVE_CONFIG.",
        },
    ],
}

UNSUPPORTED = {
    "printer-Ender-3V3SE.cfg": [
        "Vendor-only [prtouch_v2] and [z_compensate] modules and macros "
        "(Z_OFFSET_AUTO, Z_OFFSET_CALIBRATION, CX_PRINT_LEVELING_CALIBRATION, "
        "CXSAVE_CONFIG) have no implementation in pinned Klipper v0.14.0; "
        "GD32F303RET6 also has no pinned upstream target. Not silently "
        "removed; model stays unsupported until a real port/validation.",
    ],
    "printer-Ender-3V3KE.cfg": [
        "Non-catalog partial preset: vendor-only prtouch_v2/z_compensate sections, "
        "removed max_accel_to_decel and vendor calibration commands; lacks include "
        "closure, virtual_sdcard and most macros. Not usable.",
    ],
}

DISABLED_PENDING_SAFETY = {
    "printer-Ender3-Laser.cfg": [
        "Non-catalog laser profile uses removed output_pin maximum_mcu_duration=5 "
        "and high_throughput. Candidate [pwm_tool] migration caps duration at "
        "3.0s; disabled pending dedicated laser safety validation.",
    ],
    "printer-Ender3s1-103_laser_print.cfg": [
        "Non-catalog laser profile uses removed output_pin maximum_mcu_duration=5 "
        "and high_throughput. Candidate [pwm_tool] migration caps duration at "
        "3.0s; disabled pending dedicated laser safety validation.",
    ],
}

EXCLUDED = {
    "printer_test.cfg": ("excluded_test_fixture",
                          ["Test fixture missing required bltouch z_offset; not a printer model."]),
    "printer_user.cfg": ("excluded_user_placeholder",
                         ["User placeholder missing required heater_bed control/PID; not a printer model."]),
}


def _load_validation(path):
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if doc.get("schema") != "sonicpad-bootguide-stock-validation/1":
        raise ValueError("unexpected preset validation schema")
    return doc


def _legacy_helper_hashes():
    def h(s):
        return compat.sha_bytes(s.encode("utf-8"))
    return {
        "timelapse.cfg": [
            h(""),  # pre-existing empty placeholder in old slot 1
        ],
        "cx_printer.cfg": [
            h("[virtual_sdcard]\npath: ~/gcode_files\n"),
            h("[virtual_sdcard]\npath: ~/gcode_files"),
            h("[virtual_sdcard]\npath: /root/printer_data/gcodes\n"),
            h("[virtual_sdcard]\npath: /root/printer_data/gcodes"),
            h("[virtual_sdcard]\npath: /mnt/UDISK/.crealityprint/upload\n"),
        ],
    }


def build(stock_dir, catalog_path, builder_manifest_path, validation_path, out_path,
          builder_overrides=None):
    stock_dir = Path(stock_dir)
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    builder = json.loads(Path(builder_manifest_path).read_text(encoding="utf-8"))
    validation = _load_validation(validation_path)
    builder_overrides = builder_overrides or {}
    entries = catalog["entries"]
    origin_to_model = {e["origin_file"]: e for e in entries}
    original_val = validation["original"]
    after_migrations = validation.get("after_migrations") or {}
    presets = {}
    helpers = {}
    closure_union = set()
    for p in sorted(stock_dir.glob("printer*.cfg")):
        name = p.name
        original_bytes = p.read_bytes()
        original_text = original_bytes.decode("utf-8", errors="replace")
        closure = compat.include_closure_from_text(original_text, stock_dir)
        closure_union.update(closure)
        model = origin_to_model.get("/usr/share/klipper-brain/printer_config/config/" + name)
        if name in UNSUPPORTED:
            compatibility = "unsupported"
            reasons = list(UNSUPPORTED[name])
            migrations = []
        elif name in DISABLED_PENDING_SAFETY:
            compatibility = "disabled_pending_safety"
            reasons = list(DISABLED_PENDING_SAFETY[name])
            migrations = []
        elif name in EXCLUDED:
            compatibility, reasons = EXCLUDED[name]
            migrations = []
        elif name in MIGRATIONS:
            compatibility = "migrated"
            reasons = []
            migrations = MIGRATIONS[name]
        elif model is not None:
            compatibility = "ready"
            reasons = []
            migrations = []
        else:
            compatibility = "compatible_non_catalog"
            reasons = []
            migrations = []
        adapted_text, applied = compat.apply_migrations(
            original_text, {"migrations": migrations})
        adapted_bytes = adapted_text.encode("utf-8")
        vmap = original_val.get(name) or {"ok": False, "error": "missing validation result"}
        if compatibility == "migrated":
            adapted_validation = after_migrations.get(name)
            if not adapted_validation:
                raise ValueError("missing post-migration validation for " + name)
        elif compatibility in ("ready", "compatible_non_catalog"):
            adapted_validation = vmap
        else:
            adapted_validation = None
        presets[name] = {
            "bytes": len(original_bytes),
            "sha256": compat.sha_bytes(original_bytes),
            "fingerprint_stock": compat.config_fingerprint(original_text),
            "adapted_bytes": len(adapted_bytes),
            "adapted_sha256": compat.sha_bytes(adapted_bytes),
            "fingerprint_adapted": compat.config_fingerprint(adapted_text),
            "compatibility": compatibility,
            "reasons": reasons,
            "helpers": closure,
            "migrations": migrations,
            "migrations_applied": applied,
            "catalog_ids": [model["id"]] if model else [],
            "catalog_models": [model["printer_model"]] if model else [],
            "validation": {
                "original": vmap,
                "adapted": adapted_validation,
            },
        }
    for name in sorted(closure_union):
        hp = stock_dir / name
        if not hp.is_file():
            raise ValueError("helper referenced but missing: " + name)
        data = hp.read_bytes()
        helpers[name] = {"bytes": len(data), "sha256": compat.sha_bytes(data)}
    # Build catalog rows from the catalog + BootGuide builder manifest.
    builder_by_origin = {m["origin_file"]: m for m in builder.get("models", [])}
    catalog_models = {}
    for e in entries:
        name = Path(e["origin_file"]).name
        entry = presets.get(name)
        if entry is None:
            raise ValueError("catalog model preset missing: " + name)
        bm = builder_by_origin.get(e["origin_file"]) or {}
        bstatus = bm.get("overall_status") or "unknown"
        override = builder_overrides.get(e["id"]) or {}
        if override:
            bstatus = override.get("builder_status", bstatus)
        if entry["compatibility"] in ("ready", "migrated"):
            if bstatus == "blocked_unsupported":
                status = "builder_blocked"
            elif entry["compatibility"] == "migrated":
                status = "migrated"
            else:
                status = "ready"
        else:
            status = entry["compatibility"]
        reasons = list(entry["reasons"])
        if bstatus == "blocked_unsupported" and not override:
            for c in bm.get("conditions") or []:
                if c not in reasons:
                    reasons.append(c)
        catalog_models[e["id"]] = {
            "id": e["id"],
            "catalog_id": e["id"],
            "group": e.get("group"),
            "printer_model": e["printer_model"],
            "chip_model": e.get("chip_model"),
            "origin_file": e["origin_file"],
            "preset": name,
            "compatibility": status,
            "config_compatibility": entry["compatibility"],
            "builder_status": bstatus,
            "builder_supported": bstatus != "blocked_unsupported",
            "builder_override": override or None,
            "reasons": reasons,
            "helpers": entry["helpers"],
            "migrations": [m["kind"] for m in entry["migrations"]],
            "validation": entry["validation"],
        }
    counts = {}
    for e in presets.values():
        counts[e["compatibility"]] = counts.get(e["compatibility"], 0) + 1
    model_counts = {}
    for m in catalog_models.values():
        model_counts[m["compatibility"]] = model_counts.get(m["compatibility"], 0) + 1
    doc = {
        "schema": compat.SCHEMA,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "klipper_version": validation.get("klipper_version", "v0.14.0+c9559fa"),
        "stock_config_dir": "/usr/share/klipper-brain/printer_config/config",
        "catalog_source_sha256": compat.sha_file(catalog_path),
        "preset_validation_source_sha256": compat.sha_file(validation_path),
        "builder_manifest_sha256": compat.sha_file(builder_manifest_path),
        "total_presets": len(presets),
        "total_catalog_models": len(catalog_models),
        "preset_status_counts": counts,
        "catalog_status_counts": model_counts,
        "helpers": helpers,
        "known_legacy_helper_sha256": _legacy_helper_hashes(),
        "presets": presets,
        "catalog_models": catalog_models,
        "blocked_models": {k: {"compatibility": v["compatibility"],
                                "builder_status": v["builder_status"],
                                "reasons": v["reasons"]}
                           for k, v in catalog_models.items()
                           if v["compatibility"] not in ("ready", "migrated")},
    }
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
    return json.loads(out_path.read_text(encoding="utf-8"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stock-dir", required=True, type=Path)
    ap.add_argument("--catalog", type=Path, required=True)
    ap.add_argument("--builder-manifest", required=True, type=Path)
    ap.add_argument("--validation", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    doc = build(args.stock_dir, args.catalog, args.builder_manifest,
                args.validation, args.out)
    print(json.dumps({"out": str(args.out), "presets": doc["total_presets"],
                      "catalog_models": doc["total_catalog_models"],
                      "preset_status_counts": doc["preset_status_counts"],
                      "catalog_status_counts": doc["catalog_status_counts"]},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
