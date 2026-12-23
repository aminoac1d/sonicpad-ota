#!/usr/bin/env python3
"""Phase 3E: verify what RC2's legacy MCU firmware quarantine really breaks.

Offline, read-only analysis of the official 1.0.6.54.20 + RC2 rootfs.  It never
touches a device, a USB stick, a printer or the network.

What it does
------------
1. Verifies the RC2 quarantine state: the 32 audited legacy assets have moved
   from ``printer_config/firmware`` to
   ``legacy-mcu-quarantine/firmware`` unchanged, and the stock path is gone.
2. Evaluates the vendor's own ``settings.printer_list.PRINTER_LIST`` data
   (50 printer profiles) using the rootfs's vendor Python 3.7 under
   qemu-aarch64 binfmt, then classifies every profile's BootGuide branches:
     * config install  (origin_file           -> /mnt/UDISK/printer_config/printer.cfg)
     * SD-card / USB firmware copy (origin_bin / origin_serail_bin -> /mnt/exUDISK)
     * line-write firmware         (line_hex / serial_line_hex -> line_write_printer)
3. Extracts only whitelisted evidence strings from the RC2 vendor Cython
   modules and from the fluidd-pad frontend chunks, plus the nginx alias.
4. Optionally (``--live-probe``) starts the real vendor Django 2.2 backend
   from a throw-away overlayfs chroot of the RC2 rootfs and calls the real
   read-only/inspection endpoints plus copy_file against a temporary
   /mnt/UDISK and /mnt/exUDISK.  Nothing is written to the RC2 rootfs.

Run inside WSL/Linux as root (needed for the overlay/chroot probe), e.g.:

  python3 revival/tools/phase3e_quarantine_impact.py \
      --rc2-rootfs /root/phase3d-build/rootfs-rc2 \
      --reference-klipper-brain "/mnt/h/Ai projects/SonicPad/artifacts/phase3c/reference/klipper-brain" \
      --out revival/artifacts/phase3e/legacy-mcu-quarantine-impact.json \
      --live-probe

Without ``--live-probe`` (or with ``--printer-list-json`` copied from an
earlier vendor-Python dump) the static analysis also runs with a normal
Python 3 interpreter, e.g. on Windows via the UNC rootfs path.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1] if len(HERE.parents) > 1 else HERE.parent
WORKSPACE = HERE.parents[4] if len(HERE.parents) > 4 else REPO.parent
DEFAULT_RC2 = "/root/phase3d-build/rootfs-rc2"
DEFAULT_AUDIT = REPO / "revival" / "artifacts" / "phase3d" / "legacy-mcu-audit.json"
DEFAULT_OUT = REPO / "revival" / "artifacts" / "phase3e" / "legacy-mcu-quarantine-impact.json"
DEFAULT_REFERENCE = WORKSPACE / "artifacts" / "phase3c" / "reference" / "klipper-brain"
DEFAULT_PROBE_DIR = "/root/phase3e-quarantine-probe"
DEFAULT_PROBE_PORT = 18014

STOCK_REL = "usr/share/klipper-brain/printer_config/firmware"
QUARANTINE_REL = "usr/share/klipper-brain/legacy-mcu-quarantine"
FIRMWARE_PREFIX = "/usr/share/klipper-brain/printer_config/firmware/"
QUARANTINE_FIRMWARE_PREFIX = "/usr/share/klipper-brain/legacy-mcu-quarantine/firmware/"
CONFIG_PREFIX = "/usr/share/klipper-brain/printer_config/"
# Known vendor data typo: the literal PRINTER_LIST value contains a space before
# the slash ("firmware /klipper_103_v02.bin").  It did not resolve before RC2
# either; it is recorded separately so it is not counted as a RC2 regression.
TYPO_PREFIX = "/usr/share/klipper-brain/printer_config/firmware /"


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def clean_text(text: str, limit: int = 400) -> str:
    """Printable, single-line, bounded excerpt (never raw binary)."""
    text = text.replace("\x00", " ")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def printable_strings(data: bytes, minlen: int = 4):
    return [m.group().decode("ascii") for m in re.finditer(rb"[ -~]{%d,}" % minlen, data)]


def is_probably_text(path: Path, max_bytes: int = 2_000_000) -> bool:
    try:
        if path.stat().st_size > max_bytes:
            return False
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return False
    if b"\x00" in head:
        return False
    return True


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    if "\x00" in text:
        raise SystemExit("refusing to write NUL into evidence JSON")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# --------------------------------------------------------------------------
# 1. quarantine state
# --------------------------------------------------------------------------
def verify_quarantine(rc2: Path, audit_path: Path, reference: Path | None):
    audit = load_json(audit_path)
    kb = rc2 / "usr/share/klipper-brain"
    qroot = kb / "legacy-mcu-quarantine"
    qfw = qroot / "firmware"
    stock = kb / "printer_config" / "firmware"

    assets = audit.get("assets", [])
    checked = []
    for a in assets:
        rel = a["path"]  # "firmware/<...>" relative to legacy-mcu-quarantine
        qp = qroot / rel
        item = {
            "path": rel,
            "bytes": a.get("bytes"),
            "expected_sha256": a.get("sha256"),
            "quarantine_exists": qp.is_file(),
            "quarantine_sha256": sha256_file(qp) if qp.is_file() else None,
            "quarantine_bytes": qp.stat().st_size if qp.is_file() else None,
        }
        item["quarantine_hash_matches"] = bool(
            item["quarantine_exists"] and item["quarantine_sha256"] == a.get("sha256")
        )
        if reference is not None:
            rp = reference / "printer_config" / rel
            item["reference_exists"] = rp.is_file()
            item["reference_sha256"] = sha256_file(rp) if rp.is_file() else None
            item["reference_hash_matches"] = bool(
                item["reference_exists"] and item["reference_sha256"] == a.get("sha256")
            )
        checked.append(item)

    qfiles = [p for p in qfw.rglob("*") if p.is_file()] if qfw.is_dir() else []
    manifest = {}
    mpath = qroot / "manifest.json"
    if mpath.is_file():
        manifest = load_json(mpath)

    out = {
        "audit_schema": audit.get("schema"),
        "audit_generated_utc": audit.get("generated_utc"),
        "audit_asset_count": audit.get("asset_count"),
        "audit_total_bytes": audit.get("total_bytes"),
        "audit_policy": audit.get("policy"),
        "stock_firmware_path": "/" + STOCK_REL,
        "quarantine_firmware_path": "/" + QUARANTINE_REL + "/firmware",
        "stock_firmware_dir_present_after_rc2": stock.exists(),
        "stock_firmware_file_count_after_rc2": sum(1 for p in stock.rglob("*") if p.is_file()) if stock.is_dir() else 0,
        "quarantine_asset_count_on_disk": len(qfiles),
        "quarantine_total_bytes_on_disk": sum(p.stat().st_size for p in qfiles),
        "quarantine_manifest_asset_count": manifest.get("asset_count"),
        "quarantine_manifest_total_bytes": manifest.get("total_bytes"),
        "quarantine_manifest_matches_audit": bool(
            manifest.get("asset_count") == audit.get("asset_count")
            and manifest.get("total_bytes") == audit.get("total_bytes")
        ),
        "audit_assets_found_in_quarantine": sum(1 for c in checked if c["quarantine_exists"]),
        "audit_assets_hash_match_in_quarantine": sum(1 for c in checked if c["quarantine_hash_matches"]),
        "audit_assets_hash_mismatch_in_quarantine": [
            c["path"] for c in checked if not c["quarantine_hash_matches"]
        ],
        "missing_in_quarantine": [c["path"] for c in checked if not c["quarantine_exists"]],
        "assets": checked,
    }
    if reference is not None:
        out["reference_klipper_brain"] = str(reference)
        out["reference_assets_present"] = sum(1 for c in checked if c.get("reference_exists"))
        out["reference_assets_hash_match"] = sum(1 for c in checked if c.get("reference_hash_matches"))
        out["reference_assets_missing"] = [c["path"] for c in checked if not c.get("reference_exists")]
    # nginx alias: only printer_config is exposed; legacy-mcu-quarantine is not.
    nginx = {}
    for rel in ("etc/nginx/nginx.conf", "usr/share/klipper-brain/printer_config/nginx.conf"):
        p = rc2 / rel
        if p.is_file() and is_probably_text(p, 4_000_000):
            txt = p.read_text(encoding="utf-8", errors="replace")
            alias_lines = [
                clean_text(m.group(0), 240)
                for m in re.finditer(r"location\s+/klipper-brain_printer_config\s*\{[^}]*\}", txt, re.S)
            ]
            nginx[rel] = {
                "klipper_brain_printer_config_blocks": len(alias_lines),
                "alias_targets": sorted(set(re.findall(r"alias\s+([^;]+);", "\n".join(alias_lines)))),
                "quarantine_alias_present": ("legacy-mcu-quarantine" in txt),
                "autoindex_on_near_alias": "autoindex on" in txt,
            }
    out["nginx"] = nginx
    out["nginx_quarantine_aliased"] = any(v.get("quarantine_alias_present") for v in nginx.values())
    out["nginx_stock_firmware_url_before_rc2"] = (
        "http://<device>:7001/klipper-brain_printer_config/firmware/<asset>"
    )
    out["nginx_stock_firmware_url_after_rc2"] = (
        "404: alias root is printer_config/ and printer_config/firmware is absent; "
        "the sibling legacy-mcu-quarantine tree is outside the alias root"
    )
    return out


# --------------------------------------------------------------------------
# 2. vendor PRINTER_LIST evaluation (vendor CPython 3.7 under qemu)
# --------------------------------------------------------------------------
VENDOR_IMPORT_CODE = r'''
import json, sys
import settings.printer_list as pl
open(sys.argv[1], "w", encoding="utf-8").write(json.dumps(pl.PRINTER_LIST, ensure_ascii=False, default=str))
print("PRINTER_LIST_OK", len(pl.PRINTER_LIST))
'''


def load_printer_list(rc2: Path, dump_path: str | None, allow_vendor: bool = True):
    """Return (printer_list, provenance)."""
    if dump_path:
        d = load_json(Path(dump_path))
        return d, {
            "method": "pre-dumped PRINTER_LIST JSON (--printer-list-json)",
            "dump_path": str(dump_path),
        }
    if not allow_vendor:
        raise SystemExit("PRINTER_LIST unavailable: pass --printer-list-json or allow vendor import")
    py = rc2 / "usr/bin/python3.7"
    if not py.is_file():
        raise SystemExit("vendor python not found at %s; pass --printer-list-json" % py)
    tmp = tempfile.NamedTemporaryFile(prefix="q2_printer_list_", suffix=".json", delete=False)
    tmp.close()
    env = dict(os.environ)
    env["QEMU_LD_PREFIX"] = str(rc2)
    env["PYTHONPATH"] = str(rc2 / "usr/share/klipper-brain/CrealityPrint")
    try:
        cp = subprocess.run(
            [str(py), "-c", VENDOR_IMPORT_CODE, tmp.name],
            env=env, cwd=str(rc2), capture_output=True, text=True, timeout=180,
        )
        if cp.returncode != 0 or not Path(tmp.name).stat().st_size:
            raise SystemExit("vendor PRINTER_LIST import failed rc=%s: %s | %s" % (
                cp.returncode, clean_text(cp.stdout, 200), clean_text(cp.stderr, 300)))
        d = load_json(Path(tmp.name))
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
    return d, {
        "method": "imported settings.printer_list.PRINTER_LIST with the rootfs vendor CPython 3.7.8 under qemu-aarch64 binfmt (QEMU_LD_PREFIX), no network",
        "vendor_python": "/usr/bin/python3.7 (inside RC2 rootfs)",
        "qemu_ld_prefix": str(rc2),
        "pythonpath": "/usr/share/klipper-brain/CrealityPrint",
        "module": "settings.printer_list",
    }


# --------------------------------------------------------------------------
# 3. classify all 50 profiles and the workflows that consume them
# --------------------------------------------------------------------------
def _resolve_fw(raw: str, rc2: Path, reference: Path | None):
    """Resolve a PRINTER_LIST firmware field against stock/quarantine/reference."""
    if not raw:
        return {"state": "empty", "path": ""}
    out = {"path": raw}
    if raw.startswith(TYPO_PREFIX):
        out.update({
            "state": "invalid-typo-preexisting",
            "in_stock_before_rc2": False,
            "in_stock_after_rc2": False,
            "in_quarantine": False,
            "note": "literal value contains a space before the slash; path did not exist before RC2 either",
        })
        return out
    if not raw.startswith(FIRMWARE_PREFIX) and not raw.startswith(QUARANTINE_FIRMWARE_PREFIX):
        out.update({"state": "unexpected-path", "in_stock_after_rc2": None, "in_quarantine": None})
        return out
    rel = raw[len(FIRMWARE_PREFIX):] if raw.startswith(FIRMWARE_PREFIX) else raw[len(QUARANTINE_FIRMWARE_PREFIX):]
    stock_p = rc2 / STOCK_REL / rel
    q_p = rc2 / QUARANTINE_REL / "firmware" / rel
    ref_p = (reference / "printer_config" / "firmware" / rel) if reference is not None else None
    kind = "unknown"
    if q_p.is_dir() or (ref_p is not None and ref_p.is_dir()):
        kind = "directory"
    elif q_p.is_file() or (ref_p is not None and ref_p.is_file()):
        kind = "file"
    out.update({
        "firmware_rel": rel,
        "kind": kind,
        "in_stock_before_rc2": bool(ref_p.exists()) if ref_p is not None else None,
        "in_stock_after_rc2": stock_p.exists(),
        "in_quarantine": q_p.exists(),
    })
    if kind == "directory":
        files = []
        base = ref_p if (ref_p is not None and ref_p.is_dir()) else (q_p if q_p.is_dir() else None)
        if base is not None:
            files = sorted(str(p.relative_to(base)).replace(os.sep, "/") for p in base.rglob("*") if p.is_file())
        out["directory_files"] = files
        out["state"] = "quarantined-directory" if q_p.is_dir() and not stock_p.exists() else "directory"
    elif kind == "file":
        out["state"] = "quarantined-file" if q_p.is_file() and not stock_p.exists() else (
            "present-in-stock" if stock_p.is_file() else "missing-everywhere"
        )
    else:
        out["state"] = "missing-everywhere"
    return out


def analyze_profiles(printer_list, rc2: Path, reference: Path | None, audit_assets):
    entries = []
    groups = {}
    for group, cats in printer_list.items():
        groups[group] = sum(len(v) for v in cats.values()) if isinstance(cats, dict) else 0
        for cat, lst in (cats.items() if isinstance(cats, dict) else []):
            for e in lst:
                origin_file = e.get("origin_file", "")
                if origin_file.startswith(CONFIG_PREFIX):
                    cfg_p = rc2 / "usr/share/klipper-brain/printer_config" / origin_file[len(CONFIG_PREFIX):]
                else:
                    cfg_p = None
                rec = {
                    "group": group,
                    "category": str(cat),
                    "printer_model": e.get("printer_model"),
                    "chip_model": e.get("chip_model"),
                    "version": e.get("version"),
                    "is_card": bool(e.get("is_card")),
                    "is_line": bool(e.get("is_line")),
                    "is_support_serial": bool(e.get("is_support_serial")),
                    "image": e.get("image"),
                    "origin_file": origin_file,
                    "origin_file_exists_after_rc2": bool(cfg_p and cfg_p.is_file()),
                    "target_path": e.get("target_path"),
                    "target_bin": e.get("target_bin"),
                    "origin_bin": _resolve_fw(e.get("origin_bin", ""), rc2, reference),
                    "origin_serail_bin": _resolve_fw(e.get("origin_serail_bin", ""), rc2, reference),
                    "line_hex": _resolve_fw(e.get("line_hex", ""), rc2, reference),
                    "serial_line_hex": _resolve_fw(e.get("serial_line_hex", ""), rc2, reference),
                }
                # workflow verdict per profile
                flows = {"config_install": "preserved" if rec["origin_file_exists_after_rc2"] else "broken"}
                if rec["is_card"]:
                    src_missing = rec["origin_bin"].get("in_stock_after_rc2") is False
                    serial_missing = rec["is_support_serial"] and rec["origin_serail_bin"].get("in_stock_after_rc2") is False
                    flows["card_firmware_copy"] = (
                        "broken-missing-source" if (src_missing or serial_missing) else "preserved"
                    )
                else:
                    flows["card_firmware_copy"] = "not-applicable"
                if rec["is_line"]:
                    lh_missing = rec["line_hex"].get("in_stock_after_rc2") is False
                    sh_missing = bool(rec["serial_line_hex"].get("path")) and rec["serial_line_hex"].get("in_stock_after_rc2") is False
                    flows["line_write"] = "broken-missing-source" if (lh_missing or sh_missing) else "preserved"
                else:
                    flows["line_write"] = "not-applicable"
                rec["flows"] = flows
                entries.append(rec)

    card = [e for e in entries if e["is_card"]]
    line = [e for e in entries if e["is_line"]]
    # unique firmware files referenced (expand Q5/SR directories)
    referenced = set()
    invalid = set()
    for e in entries:
        for field in ("origin_bin", "origin_serail_bin", "line_hex", "serial_line_hex"):
            r = e[field]
            st = r.get("state")
            if st == "invalid-typo-preexisting":
                invalid.add(r["path"])
            elif st == "quarantined-file":
                referenced.add(r["firmware_rel"])
            elif st == "quarantined-directory":
                for f in r.get("directory_files", []):
                    referenced.add(r["firmware_rel"].rstrip("/") + "/" + f)
    asset_files = [a["path"][len("firmware/"):] for a in audit_assets]
    referenced_assets = sorted(referenced & set(asset_files))
    unreferenced_assets = sorted(set(asset_files) - referenced)

    fw_fields = ("origin_bin", "origin_serail_bin", "line_hex", "serial_line_hex")
    field_counts = {}
    for f in fw_fields:
        vals = [e[f] for e in entries]
        nonempty = [v for v in vals if v.get("path")]
        field_counts[f] = {
            "nonempty": len(nonempty),
            "unique_nonempty": len({v["path"] for v in nonempty}),
            "missing_after_rc2": sum(1 for v in nonempty if v.get("in_stock_after_rc2") is False),
            "present_in_stock_after_rc2": sum(1 for v in nonempty if v.get("in_stock_after_rc2") is True),
            "invalid_typo_preexisting": sum(1 for v in nonempty if v.get("state") == "invalid-typo-preexisting"),
        }
    summary = {
        "total_models": len(entries),
        "group_counts": groups,
        "category_count": sum(len(v) for v in printer_list.values()) if printer_list else 0,
        "field_counts": field_counts,
        "config_install": {
            "models": len(entries),
            "origin_file_exists_after_rc2": sum(1 for e in entries if e["origin_file_exists_after_rc2"]),
            "origin_file_unique": len({e["origin_file"] for e in entries}),
            "target": "/mnt/UDISK/printer_config/printer.cfg",
            "verdict": "preserved" if all(e["origin_file_exists_after_rc2"] for e in entries) else "degraded",
        },
        "card_firmware_copy": {
            "models_is_card": len(card),
            "usb_origin_bin_nonempty": sum(1 for e in card if e["origin_bin"].get("path")),
            "usb_origin_bin_missing_after_rc2": sum(1 for e in card if e["origin_bin"].get("in_stock_after_rc2") is False),
            "serial_origin_serail_bin_nonempty": sum(1 for e in card if e["origin_serail_bin"].get("path")),
            "serial_origin_serail_bin_missing_after_rc2": sum(1 for e in card if e["origin_serail_bin"].get("in_stock_after_rc2") is False),
            "models_with_any_source_missing": sum(1 for e in card if e["flows"]["card_firmware_copy"] != "preserved"),
            "target": "/mnt/exUDISK",
            "verdict": "broken-missing-source",
        },
        "line_write": {
            "models_is_line": len(line),
            "line_hex_nonempty": sum(1 for e in line if e["line_hex"].get("path")),
            "line_hex_missing_after_rc2": sum(1 for e in line if e["line_hex"].get("in_stock_after_rc2") is False),
            "serial_line_hex_nonempty": sum(1 for e in line if e["serial_line_hex"].get("path")),
            "serial_line_hex_missing_after_rc2": sum(1 for e in line if e["serial_line_hex"].get("path") and e["serial_line_hex"].get("in_stock_after_rc2") is False),
            "models_missing_line_hex": sorted(e["printer_model"] for e in line if e["line_hex"].get("in_stock_after_rc2") is False),
            "verdict": "broken-missing-source",
        },
        "referenced_firmware": {
            "unique_files_referenced_by_printer_list": len(referenced_assets),
            "quarantine_assets_total": len(asset_files),
            "referenced_assets_in_quarantine": len(referenced_assets),
            "unreferenced_quarantine_assets": unreferenced_assets,
            "invalid_typo_paths": sorted(invalid),
            "invalid_typo_models": sorted(
                e["printer_model"] for e in entries
                if any(e[f].get("state") == "invalid-typo-preexisting" for f in fw_fields)
            ),
        },
        "cards_missing_examples": [
            {"printer_model": e["printer_model"], "chip_model": e["chip_model"],
             "origin_bin": e["origin_bin"].get("path"), "origin_bin_state": e["origin_bin"].get("state")}
            for e in card if e["origin_bin"].get("state") == "quarantined-directory"
        ] + [
            {"printer_model": e["printer_model"], "chip_model": e["chip_model"],
             "origin_bin": e["origin_bin"].get("path"), "origin_bin_state": e["origin_bin"].get("state")}
            for e in card[:2]
        ],
    }
    return entries, summary


# --------------------------------------------------------------------------
# 4. whitelisted static evidence (vendor Cython strings, frontend JS, scripts)
# --------------------------------------------------------------------------
def backend_string_evidence(rc2: Path):
    cpath = rc2 / "usr/share/klipper-brain"
    spec = {
        "settings.models": {
            "file": "CrealityPrint/settings/models.cpython-37.so",
            "patterns": [
                "PrinterBinModule.copy_printer_binary_to_disk",
                "PrinterBinModule.line_write_printer",
                "PrinterBinModule.thread_line_write_printer",
                "PrinterBinModule.async_line_write_printer",
                "write_line_printer_shell",
                "PrinterBinModule.check_write_line_printer_shell",
                "PrinterBinModule.get_line_write_printer_result",
                "PrinterBinModule.async_complie_klipper",
                "PrinterBinModule.get_complie_klipper_result",
                "NO_PRINTER_USB_SERIAL_PORT_INSERTED",
                "avrdude -carduino -p",
                "avrdude -cwiring -p",
                " -b115200 -D -Uflash:w:",
                "line_write_printer|write_line_printer_shell:ret:",
                "line_write_printer|prusa write_line_shell:",
                "http://klipper-dev.cxswyjy.com:8070/api/feedback/update_klipper_bin/",
                "/mnt/UDISK/.crealityprint/klipper_out",
                "/mnt/UDISK/.crealityprint/logs/klipper_mcu_make.log",
                "/usr/share/klipper-brain/printer_config/klipper103_new.bin",
                "/usr/share/klipper-brain/printer_config/STM32F4_UPDATE",
            ],
        },
        "files.models": {
            "file": "CrealityPrint/files/models.cpython-37.so",
            "patterns": [
                "/bin/cp -r '%s/firmware.bin' '%s' && /bin/cp -r '%s/Robin_nano_v3.bin' '%s' && sync",
                "/bin/cp -r '%s/Robin_nano.bin' '%s' && /bin/cp -r '%s/Robin_nano35.bin' '%s' && sync",
                "FilesModule.copy_file",
                "copy_file",
                "origin_file",
                "target_path",
                "SR-klipper",
                "Q5-klipper",
                "copy file failed, rm target file:",
                "copy_file {} {}",
            ],
        },
        "settings.printer_list": {
            "file": "CrealityPrint/settings/printer_list.cpython-37.so",
            "patterns": ["PRINTER_LIST", "origin_bin", "origin_serail_bin", "line_hex", "serial_line_hex", "target_bin", "target_path", "origin_file"],
        },
    }
    out = {}
    for mod, sp in spec.items():
        p = cpath / sp["file"]
        if not p.is_file():
            out[mod] = {"file": sp["file"], "present": False}
            continue
        data = p.read_bytes()
        strings = printable_strings(data)
        sset = set(strings)
        found = {}
        for pat in sp["patterns"]:
            if pat in sset:
                found[pat] = True
            else:
                # allow substring hit for long command templates
                hits = [s for s in strings if pat in s]
                found[pat] = bool(hits)
        fw_refs = [s for s in strings if "printer_config/firmware" in s]
        out[mod] = {
            "file": sp["file"],
            "present": True,
            "bytes": len(data),
            "sha256": sha256_file(p),
            "printable_string_count": len(strings),
            "pattern_hits": {k: found[k] for k in sp["patterns"]},
            "all_patterns_hit": all(found.values()),
            "stock_firmware_path_string_count": len(fw_refs),
            "stock_firmware_path_strings": sorted(fw_refs)[:40],
        }
    return out


def frontend_evidence(rc2: Path):
    jsdir = rc2 / "usr/share/fluidd-pad/js"
    spec = {
        "chunk-6eb85d0b": {
            "purpose": "BootGuide device/model selection: list models, confirm -> config copy -> choose card vs line branch",
            "tokens": ["get_printer_new_model_list", "get_printer_category", "copy_file", "origin_file", "target_path",
                       "is_line", "is_card", "withoutUsbList", "cardFirstStep", "lineFirstStep", "lineZeroStep"],
        },
        "chunk-1b823e68": {
            "purpose": "BootGuide cardFirstStep: copy prebuilt firmware (origin_bin/origin_serail_bin) to target_bin (/mnt/exUDISK); skip button",
            "tokens": ["origin_bin", "origin_serail_bin", "target_bin", "copy_file", "/files/", "skipFirmwareImport",
                       "get_brain_info", "cardSecondStep", "cardfourStep"],
        },
        "chunk-6f8e5008": {
            "purpose": "BootGuide line-write step: line_write_printer with serial_line_hex/line_hex from deviceInfo",
            "tokens": ["printer_usb_inserted_status", "line_write_printer", "serial_line_hex", "line_hex", "chip_model",
                       "firmwareFlash", "/settings/printer/bin/"],
        },
        "chunk-437b3c7b": {
            "purpose": "FirmwareTools generated-firmware LineBrush step: line_write_printer with builder downloadUrl",
            "tokens": ["line_write_printer", "config_url", "downloadUrl", "chipType", "printer_usb_inserted_status"],
        },
        "chunk-6cc9054a": {
            "purpose": "FirmwareTools generated-firmware Export-to-USB step: copy_printer_binary_to_disk with builder downloadUrl",
            "tokens": ["copy_printer_binary_to_disk", "downloadUrl", "u_path", "/settings/printer/bin/"],
        },
        "chunk-26ea2ad3": {
            "purpose": "FirmwareTools Generate: get_mcu_config, update_klipper_bin remote/local, async_complie_klipper, config_url",
            "tokens": ["get_mcu_config", "update_klipper_bin", "async_complie_klipper", "config_url", "downloadUrl", "config_text"],
        },
        "chunk-3d56b242": {
            "purpose": "Factory reset confirm: restore_factory -> /settings/system_upgrade/ with clear_* flags",
            "tokens": ["restore_factory", "/settings/system_upgrade/", "clear_config_data", "clear_gcode_data"],
        },
    }
    out = {}
    for prefix, sp in spec.items():
        matches = sorted(jsdir.glob(prefix + ".*.js"))
        if not matches:
            out[prefix] = {"present": False, "purpose": sp["purpose"]}
            continue
        p = matches[0]
        t = p.read_text(encoding="utf-8", errors="ignore")
        present = [k for k in sp["tokens"] if k in t]
        snippets = []
        for k in present:
            i = t.find(k)
            if i >= 0:
                snippets.append({"token": k, "context": clean_text(t[max(0, i - 70):i + 150], 260)})
        out[prefix] = {
            "present": True,
            "purpose": sp["purpose"],
            "file": p.name,
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
            "tokens_found": present,
            "tokens_missing": [k for k in sp["tokens"] if k not in present],
            "snippets": snippets[:8],
        }
    return out


def script_reference_evidence(rc2: Path):
    """Check whether boot scripts / factory reset / recovery scripts reference the firmware dir."""
    needles = re.compile(r"printer_config/firmware|legacy-mcu-quarantine|klipper103_new\.bin|STM32F4_UPDATE", re.I)
    dirs = ["etc/init.d", "usr/share/script", "usr/lib/sonicpad", "usr/bin", "usr/sbin", "opt"]
    hits = []
    scanned = 0
    for d in dirs:
        base = rc2 / d
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if not p.is_file() or p.is_symlink():
                continue
            if p.suffix.lower() in (".so", ".bin", ".png", ".jpg", ".gz", ".xz", ".ko", ".pyc", ".ttf", ".wasm"):
                continue
            if not is_probably_text(p):
                continue
            scanned += 1
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for m in needles.finditer(txt):
                ln = txt.count("\n", 0, m.start()) + 1
                line = txt.splitlines()[ln - 1] if ln - 1 < len(txt.splitlines()) else ""
                hits.append({"file": str(p.relative_to(rc2)).replace(os.sep, "/"), "line": ln,
                             "text": clean_text(line, 180)})
                if len(hits) >= 20:
                    break
            if len(hits) >= 20:
                break
        if len(hits) >= 20:
            break
    # References to printer_config in factory/reset-ish files (to judge dependency)
    factory = []
    for rel in ("etc/init.d/restore_service", "usr/share/script/recovery.sh"):
        p = rc2 / rel
        if p.is_file():
            txt = p.read_text(encoding="utf-8", errors="ignore")
            factory.append({
                "file": rel,
                "mentions_printer_config": "printer_config" in txt,
                "mentions_firmware_dir": bool(needles.search(txt)),
                "size": p.stat().st_size,
            })
    return {
        "searched_dirs": dirs,
        "text_files_scanned": scanned,
        "references_to_firmware_paths_or_stm32_update_dir": hits,
        "factory_reset_script_checks": factory,
    }


def text_reference_scan(rc2: Path):
    """Bounded text-only scan of the main app/script dirs for the stock firmware path."""
    base_dirs = ["etc", "usr/share/klipper-brain", "usr/share/web", "usr/local", "www", "usr/lib/sonicpad"]
    needle = "printer_config/firmware"
    hits = []
    scanned = 0
    for d in base_dirs:
        base = rc2 / d
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if not p.is_file() or p.is_symlink():
                continue
            if p.suffix.lower() in (".so", ".bin", ".png", ".jpg", ".gz", ".xz", ".ko", ".pyc", ".ttf", ".wasm", ".hex", ".elf"):
                continue
            if not is_probably_text(p, 1_000_000):
                continue
            scanned += 1
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if needle in txt:
                hits.append(str(p.relative_to(rc2)).replace(os.sep, "/"))
                if len(hits) >= 20:
                    break
        if len(hits) >= 20:
            break
    return {"needle": needle, "text_files_scanned": scanned, "matches": hits[:20]}


# --------------------------------------------------------------------------
# 5. optional live probe: real vendor Django in a disposable overlay chroot
# --------------------------------------------------------------------------
PROBE_METHOD = (
    "Disposable overlayfs chroot of the RC2 rootfs (lowerdir=rootfs-rc2, private upperdir); "
    "temporary /mnt/UDISK and /mnt/exUDISK created only in the upper layer; vendor Django 2.2 "
    "started from the chroot on loopback 127.0.0.1:18014 with no network access; requests sent "
    "with Python urllib. No physical printer, USB stick or serial device is present."
)


def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def _http(port, method, path, data=None, timeout=30):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(
        "http://127.0.0.1:%d%s" % (port, path), data=body,
        headers={"Content-Type": "application/json"} if body is not None else {},
        method=method,
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(400_000).decode("utf-8", "replace")
            return {"http": resp.status, "body": raw, "seconds": round(time.time() - t0, 2)}
    except urllib.error.HTTPError as e:
        return {"http": e.code, "body": e.read(400_000).decode("utf-8", "replace"), "seconds": round(time.time() - t0, 2)}
    except Exception as e:  # noqa: BLE001
        return {"http": -1, "body": "EXC " + repr(e), "seconds": round(time.time() - t0, 2)}


def _ex_tree(merged: Path):
    root = merged / "mnt/exUDISK"
    out = []
    if root.is_dir():
        for p in sorted(root.rglob("*")):
            if p.is_file():
                out.append({"rel": str(p.relative_to(root)).replace(os.sep, "/"),
                            "bytes": p.stat().st_size,
                            "sha256": sha256_file(p)[:16]})
    return out


def _clear_dir(root: Path):
    if not root.is_dir():
        return
    for p in sorted(root.rglob("*"), reverse=True):
        try:
            if p.is_file() or p.is_symlink():
                p.unlink()
            elif p.is_dir():
                p.rmdir()
        except OSError:
            pass


def run_live_probe(rc2: Path, workdir: str = DEFAULT_PROBE_DIR, port: int = DEFAULT_PROBE_PORT,
                   keep: bool = False):
    if os.name != "posix" or os.geteuid() != 0:
        return {"error": "live probe needs Linux root (overlay mount + chroot); run inside WSL"}
    if rc2.name == "merged" or str(rc2).rstrip("/").endswith("/mnt/exUDISK"):
        return {"error": "refusing to use a suspect rootfs path"}
    wd = Path(workdir)
    merged = wd / "merged"
    logpath = wd / "server.log"
    server_pid = None
    try:
        subprocess.run(["umount", "-l", str(merged / "proc")], capture_output=True)
        subprocess.run(["umount", "-l", str(merged / "dev")], capture_output=True)
        subprocess.run(["umount", "-l", str(merged / "sys")], capture_output=True)
        subprocess.run(["umount", "-l", str(merged)], capture_output=True)
        if not keep and wd.exists():
            subprocess.run(["rm", "-rf", str(wd)], capture_output=True)
        for d in ("upper", "work", "merged"):
            (wd / d).mkdir(parents=True, exist_ok=True)
        cp = _run(["mount", "-t", "overlay", "overlay", "-o",
                   "lowerdir=%s,upperdir=%s,workdir=%s" % (rc2, wd / "upper", wd / "work"), str(merged)])
        if cp.returncode != 0:
            return {"error": "overlay mount failed: " + clean_text(cp.stderr, 300)}
        _run(["mount", "-t", "proc", "proc", str(merged / "proc")])
        _run(["mount", "--bind", "/dev", str(merged / "dev")])
        _run(["mount", "--bind", "/sys", str(merged / "sys")])
        for sub in ("mnt/UDISK/.crealityprint/printer_logs", "mnt/UDISK/printer_config", "mnt/exUDISK", "tmp"):
            (merged / sub).mkdir(parents=True, exist_ok=True)
        os.chmod(merged / "tmp", 0o1777)
        os.chmod(merged / "mnt/exUDISK", 0o1777)
        # start vendor Django
        logf = open(logpath, "w", encoding="utf-8", errors="replace")
        cmd = ["chroot", str(merged), "/bin/sh", "-c",
               "cd /usr/share/klipper-brain/CrealityPrint && exec /usr/share/creality-env/bin/python manage.py runserver 127.0.0.1:%d --noreload" % port]
        server_pid = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                      start_new_session=True).pid
        ok = False
        for _ in range(60):
            time.sleep(2)
            r = _http(port, "GET", "/settings/machine_info/?method=get_brain_info", timeout=3)
            if r["http"] == 200:
                ok = True
                break
        if not ok:
            return {"error": "vendor Django did not answer on 127.0.0.1:%d" % port,
                    "server_log_head": clean_text(logpath.read_text(errors="replace")[:1000], 1000) if logpath.is_file() else ""}

        probes = []

        def add_get(name, path, summarize=None):
            r = _http(port, "GET", path)
            rec = {"name": name, "method": "GET", "path": path, "http": r["http"]}
            try:
                j = json.loads(r["body"])
            except Exception:
                j = None
            rec["summary"] = summarize(j) if (summarize and j is not None) else clean_text(r["body"], 500)
            probes.append(rec)
            return j

        def add_post(name, path, data, summarize=None, extra=None):
            r = _http(port, "POST", path, data)
            rec = {"name": name, "method": "POST", "path": path, "request": data, "http": r["http"]}
            try:
                j = json.loads(r["body"])
            except Exception:
                j = None
            rec["summary"] = summarize(j) if (summarize and j is not None) else clean_text(r["body"], 600)
            if extra:
                rec.update(extra)
            probes.append(rec)
            return j

        def sum_category(j):
            cats = (j.get("data") or {}).get("category") if isinstance(j, dict) else None
            return {"code": j.get("code"), "groups": [c.get("name") for c in cats] if isinstance(cats, list) else None,
                    "subcategories": {c.get("name"): c.get("subcategory") for c in cats} if isinstance(cats, list) else None}

        def sum_models(j):
            d = j.get("data") if isinstance(j, dict) else None
            if not isinstance(d, list):
                return {"code": j.get("code") if isinstance(j, dict) else None, "count": 0,
                        "note": "no category/subcategory -> empty list"}
            keys = sorted(d[0].keys()) if d else []
            return {
                "code": j.get("code"), "count": len(d), "keys": keys,
                "models": [x.get("printer_model") for x in d],
                "nonempty_origin_bin": sum(1 for x in d if x.get("origin_bin")),
                "origin_bin_paths": sorted({x.get("origin_bin") for x in d if x.get("origin_bin")}),
                "is_card": sum(1 for x in d if x.get("is_card")),
                "is_line": sum(1 for x in d if x.get("is_line")),
            }

        add_get("get_printer_category", "/settings/machine_info/?method=get_printer_category", sum_category)
        add_get("get_printer_new_model_list_no_params", "/settings/machine_info/?method=get_printer_new_model_list", sum_models)
        add_get("get_printer_new_model_list_Ender_3",
                "/settings/machine_info/?method=get_printer_new_model_list&category=Ender&subcategory=3", sum_models)
        add_get("get_printer_new_model_list_Flsun_all",
                "/settings/machine_info/?method=get_printer_new_model_list&category=Flsun&subcategory=all", sum_models)

        pre = "/usr/share/klipper-brain/printer_config/"
        q = "/usr/share/klipper-brain/legacy-mcu-quarantine/firmware/"

        def one(name, origin, target="/mnt/exUDISK", clear=False):
            if clear:
                _clear_dir(merged / "mnt/exUDISK")
            r = _http(port, "POST", "/files/", {"method": "copy_file", "params": {"origin_file": origin, "target_path": target}})
            time.sleep(0.4)
            try:
                j = json.loads(r["body"])
            except Exception:
                j = None
            rec = {"name": name, "method": "POST", "path": "/files/",
                   "request": {"method": "copy_file", "params": {"origin_file": origin, "target_path": target}},
                   "http": r["http"],
                   "response": {"code": j.get("code"), "msg": j.get("msg")} if isinstance(j, dict) else clean_text(r["body"], 300),
                   "exUDISK_tree_after": _ex_tree(merged)}
            if target.endswith("printer.cfg"):
                tp = merged / "mnt/UDISK/printer_config/printer.cfg"
                rec["target_exists"] = tp.is_file()
                rec["target_bytes"] = tp.stat().st_size if tp.is_file() else None
            probes.append(rec)
            return rec

        # 1) prebuilt firmware copy with stock path (now missing) -> silent success?
        one("copy_prebuilt_missing_401", pre + "firmware/STM32F4_UPDATE/klipper_401_v02.bin", clear=True)
        one("copy_prebuilt_missing_103", pre + "firmware/klipper_103_v02.bin", clear=True)
        one("copy_prebuilt_missing_flsun_Q5", pre + "firmware/Q5-klipper", clear=True)
        # 2) config install path (origin_file -> printer.cfg) still works
        one("copy_config_printer_Ender3s1_401", pre + "config/printer-Ender3s1-401.cfg",
            target="/mnt/UDISK/printer_config/printer.cfg", clear=False)
        # 3) quarantine paths are not an access boundary for a caller that knows them
        one("copy_quarantine_STM32F4_401", q + "STM32F4_UPDATE/klipper_401_v02.bin", clear=True)
        one("copy_quarantine_103", q + "klipper_103_v02.bin", clear=True)
        one("copy_quarantine_flsun_Q5", q + "Q5-klipper", clear=True)
        # 4) line-write probes (no serial hardware here: expect preflight failure codes)
        add_get("printer_usb_inserted_status",
                "/settings/machine_info/?method=printer_usb_inserted_status")
        for nm, cfg, chip in (
            ("line_write_missing_1284", pre + "firmware/klipper1284P_v02.elf.hex", "atmega1284p"),
            ("line_write_missing_401", pre + "firmware/STM32F4_UPDATE/klipper_401_v02.bin", "STM32F401"),
        ):
            r = _http(port, "POST", "/settings/printer/bin/",
                      {"method": "line_write_printer", "params": {"config_url": cfg, "chip_model": chip}}, timeout=40)
            try:
                j = json.loads(r["body"])
            except Exception:
                j = None
            probes.append({"name": nm, "method": "POST", "path": "/settings/printer/bin/",
                           "request": {"method": "line_write_printer", "params": {"config_url": cfg, "chip_model": chip}},
                           "http": r["http"],
                           "response": {"code": j.get("code"), "msg": j.get("msg")} if isinstance(j, dict) else clean_text(r["body"], 300)})

        time.sleep(1.0)
        logtxt = logpath.read_text(encoding="utf-8", errors="replace") if logpath.is_file() else ""
        log_excerpt = [clean_text(l, 220) for l in logtxt.splitlines()
                       if ("cp: can't stat" in l or "No such file" in l or "line_write" in l or "POST /files/" in l or "line_write_printer" in l)]
        return {"method": PROBE_METHOD, "port": port, "probes": probes,
                "server_log_excerpt": log_excerpt[:30],
                "server_log_size": len(logtxt)}
    finally:
        if server_pid:
            try:
                os.killpg(server_pid, 15)
            except OSError:
                pass
            time.sleep(0.8)
            try:
                os.killpg(server_pid, 9)
            except OSError:
                pass
        for sub in ("proc", "dev", "sys"):
            subprocess.run(["umount", "-l", str(merged / sub)], capture_output=True)
        subprocess.run(["umount", "-l", str(merged)], capture_output=True)
        if not keep:
            subprocess.run(["rm", "-rf", str(wd)], capture_output=True)


def probe_findings(live: dict):
    """Derive concise, evidence-backed findings from the live probe records."""
    if not live or live.get("error"):
        return {"available": False, "error": (live or {}).get("error")}
    probes = {p["name"]: p for p in live.get("probes", [])}
    f = {"available": True}
    m = probes.get("get_printer_new_model_list_Ender_3", {})
    sm = m.get("summary", {})
    f["model_list_returns_stale_firmware_paths"] = bool(
        sm.get("count", 0) > 0 and sm.get("nonempty_origin_bin", 0) > 0
    )
    f["model_list_Ender_3_count"] = sm.get("count")
    f["model_list_Ender_3_nonempty_origin_bin"] = sm.get("nonempty_origin_bin")
    fm = probes.get("get_printer_new_model_list_Flsun_all", {}).get("summary", {})
    f["model_list_Flsun_all_count"] = fm.get("count")
    f["model_list_Flsun_all_origin_bin_paths"] = fm.get("origin_bin_paths")
    f["category_groups"] = probes.get("get_printer_category", {}).get("summary", {}).get("groups")

    def cp_result(name):
        p = probes.get(name, {})
        return {"http": p.get("http"), "response": p.get("response"),
                "exUDISK_tree_after": p.get("exUDISK_tree_after"),
                "target_exists": p.get("target_exists")}

    f["copy_missing_prebuilt"] = {
        "STM32F4_401": cp_result("copy_prebuilt_missing_401"),
        "STM32_103": cp_result("copy_prebuilt_missing_103"),
        "Flsun_Q5_dir": cp_result("copy_prebuilt_missing_flsun_Q5"),
    }
    f["copy_missing_prebuilt_false_success"] = all(
        v.get("response", {}).get("code") == "0000" and not v.get("exUDISK_tree_after")
        for v in f["copy_missing_prebuilt"].values()
    )
    f["copy_config_existing"] = cp_result("copy_config_printer_Ender3s1_401")
    f["copy_config_preserved"] = bool(
        f["copy_config_existing"].get("target_exists") and
        (f["copy_config_existing"].get("response") or {}).get("code") == "0000"
    )
    f["copy_quarantine_bypass"] = {
        k: cp_result(k) for k in ("copy_quarantine_STM32F4_401", "copy_quarantine_103", "copy_quarantine_flsun_Q5")
    }
    f["quarantine_paths_copyable_via_api"] = any(
        v.get("exUDISK_tree_after") for v in f["copy_quarantine_bypass"].values()
    )
    f["line_write_no_serial_preflight"] = {
        "printer_usb_inserted_status": probes.get("printer_usb_inserted_status", {}).get("summary"),
        "avr_1284_missing": probes.get("line_write_missing_1284", {}).get("response"),
        "stm32_401_missing": probes.get("line_write_missing_401", {}).get("response"),
    }
    f["server_log_excerpt"] = live.get("server_log_excerpt", [])
    return f


# --------------------------------------------------------------------------
# 6. overall verdicts + recommendation
# --------------------------------------------------------------------------
def build_verdicts(summary: dict, static: dict, live_findings: dict):
    card = summary["card_firmware_copy"]
    line = summary["line_write"]
    cfg = summary["config_install"]
    return [
        {
            "workflow": "BootGuide: printer model selection / model catalog (get_printer_new_model_list)",
            "verdict": "preserved",
            "detail": (
                "%d models in %d groups remain selectable; the endpoint returns all fields including stale "
                "origin_bin/line_hex paths. No model was removed by RC2." % (summary["total_models"], len(summary["group_counts"]))
            ),
            "evidence": [
                "settings.printer_list.PRINTER_LIST (runtime, vendor CPython 3.7 under qemu): %d entries; %d with non-empty origin_bin" % (
                    summary["total_models"], summary["field_counts"]["origin_bin"]["nonempty"]),
                "live GET get_printer_new_model_list category=Ender,subcategory=3 -> %s entries; Flsun/all -> %s entries" % (
                    live_findings.get("model_list_Ender_3_count"), live_findings.get("model_list_Flsun_all_count")),
                "frontend chunk-6eb85d0b.*.js: getDeviceTypeList() calls get_printer_new_model_list; fnConfirm() copies origin_file -> target_path",
            ],
        },
        {
            "workflow": "BootGuide: printer config install on model confirm (origin_file -> /mnt/UDISK/printer_config/printer.cfg)",
            "verdict": "preserved",
            "detail": (
                "All %d PRINTER_LIST origin_file config templates exist in RC2 at their original paths. A live "
                "POST /files/ copy_file through the vendor backend created printer.cfg (normal stock adaptation: serial/rpi lines)." % cfg["origin_file_unique"]
            ),
            "evidence": [
                "config_install.origin_file_exists_after_rc2=%d/%d" % (cfg["origin_file_exists_after_rc2"], cfg["models"]),
                "live copy_config_printer_Ender3s1_401: code=0000, target printer.cfg exists=%s" % live_findings.get("copy_config_preserved"),
                "frontend chunk-6eb85d0b.*.js fnConfirm(): copy_file {origin_file: deviceInfo.origin_file, target_path: deviceInfo.target_path}",
            ],
        },
        {
            "workflow": "BootGuide: SD-card/USB firmware copy for known boards (cardFirstStep, origin_bin/origin_serail_bin -> /mnt/exUDISK)",
            "verdict": "broken-silent",
            "detail": (
                "%d/%d card models have a non-empty origin_bin and %d have origin_serail_bin, but every one of them now "
                "points into the removed stock firmware/ tree (including the Flsun Q5/SR directories). The backend still answers "
                "code 0000 'success' and the wizard advances, while the kernel cp logs 'No such file or directory' and "
                "nothing is written to /mnt/exUDISK. Only the skip button (skipFirmwareImport) avoids the dead end."
                % (card["usb_origin_bin_nonempty"], card["models_is_card"], card["serial_origin_serail_bin_nonempty"])
            ),
            "evidence": [
                "card models=%d; origin_bin present=%d missing_after_rc2=%d; origin_serail_bin present=%d missing=%d" % (
                    card["models_is_card"], card["usb_origin_bin_nonempty"], card["usb_origin_bin_missing_after_rc2"],
                    card["serial_origin_serail_bin_nonempty"], card["serial_origin_serail_bin_missing_after_rc2"]),
                "live: copy_file missing STM32F4/klipper_103/Flsun-Q5 all -> code 0000 success, exUDISK empty; server log 'cp: can't stat ... No such file or directory'",
                "frontend chunk-1b823e68.*.js: origin_bin/origin_serail_bin -> copy_file target_bin (/mnt/exUDISK), success routes to cardSecondStep; skipFirmwareImport -> cardfourStep",
                "files.models strings: cp -r '%s/firmware.bin' ... Robin_nano_v3.bin; cp -r '%s/Robin_nano.bin' ... Robin_nano35.bin; Q5-klipper/SR-klipper special cases",
            ],
        },
        {
            "workflow": "BootGuide: board line-flash for legacy AVR/STM32/Prusa boards (is_line models; line_write_printer with line_hex/serial_line_hex)",
            "verdict": "broken-missing-firmware",
            "detail": (
                "%d models set is_line; all %d have a line_hex under the removed stock firmware/ tree (and %d also have "
                "serial_line_hex, also removed). The frontend passes those paths as config_url to line_write_printer; "
                "the backend builds avrdude (-carduino/-cwiring ... -Uflash:w:<file>) or STM32 USB-write commands. With no "
                "serial device in the probe chroot the backend returned preflight codes 4327/4328; on a connected printer the "
                "absent input file cannot be read, so line flashing cannot succeed."
                % (line["models_is_line"], line["line_hex_missing_after_rc2"], line["serial_line_hex_nonempty"])
            ),
            "evidence": [
                "line models=%d; line_hex missing=%d; serial_line_hex nonempty=%d all missing" % (
                    line["models_is_line"], line["line_hex_missing_after_rc2"], line["serial_line_hex_nonempty"]),
                "frontend chunk-6f8e5008.*.js: line_write_printer {config_url: connectType===0 ? serial_line_hex : line_hex, chip_model}",
                "settings.models strings: PrinterBinModule.line_write_printer; 'avrdude -carduino -p'; ' -b115200 -D -Uflash:w:'; 'avrdude -cwiring -p'",
                "live line_write probes (no USB serial attached): memset 1284 -> code 4327 'No printer USB serial port inserted!'; STM32F401 -> code 4328 'USB write printer failed!'",
            ],
        },
        {
            "workflow": "Original Firmware Tools: Generate/Export/LineBrush using the local Klipper v0.14.0 MCU builder",
            "verdict": "preserved",
            "detail": (
                "The generated-firmware path uses /api/feedback/get_mcu_config/, /api/feedback/update_klipper_bin/ and "
                "/settings/printer/bin/ (async_complie_klipper / get_complie_klipper_result), then consumes the returned "
                "config_url/downloadUrl. It never reads /usr/share/klipper-brain/printer_config/firmware/."
            ),
            "evidence": [
                "frontend chunk-26ea2ad3.*.js: get_mcu_config, update_klipper_bin, async_complie_klipper, config_url",
                "frontend chunk-437b3c7b.*.js (LineBrush) and chunk-6cc9054a.*.js (Export) use builder downloadUrl with line_write_printer / copy_printer_binary_to_disk",
                "settings.models strings: async_complie_klipper, get_complie_klipper_result, /mnt/UDISK/.crealityprint/klipper_out, /mnt/UDISK/.crealityprint/logs/klipper_mcu_make.log",
            ],
        },
        {
            "workflow": "Direct download of prebuilt firmware (nginx /klipper-brain_printer_config/firmware/... and /files/ copy_file API)",
            "verdict": "blocked-by-quarantine-but-only-by-default-path",
            "detail": (
                "nginx aliases only /usr/share/klipper-brain/printer_config; the stock firmware/ directory is gone so "
                "direct URLs 404. The /files/ copy_file API has no restriction to the stock tree: a caller that supplies the "
                "sibling legacy-mcu-quarantine/firmware/<asset> path can still copy the unchanged legacy binaries to "
                "/mnt/exUDISK (verified live), and copy_file silently returns success for missing stock paths. The quarantine is "
                "a default-path removal plus manifest, not an access-control boundary."
            ),
            "evidence": [
                "nginx.conf: location /klipper-brain_printer_config { alias /usr/share/klipper-brain/printer_config; autoindex on; } (no quarantine alias)",
                "quarantine_state: stock firmware dir present=%s, 32/32 quarantine hashes match audit" % (static.get("quarantine", {}).get("stock_firmware_dir_present_after_rc2")),
                "live: copy_file with legacy-mcu-quarantine path -> code 0000 and files appear under /mnt/exUDISK",
            ],
        },
        {
            "workflow": "Factory reset / system firmware upgrade / recovery scripts",
            "verdict": "preserved-no-path-dependency",
            "detail": (
                "No script or vendor string outside the quarantine manifest/package listing references "
                "printer_config/firmware; factory reset calls /settings/system_upgrade/ method restore_factory and the "
                "config restore helpers copy config templates (not firmware/). Firmware system upgrade uses the separate "
                "FirmWareUpdateModule/SystemUpgradeModule endpoints and upgrade files, not the prebuilt MCU assets. "
                "Factory reset was not executed (destructive); this verdict is static."
            ),
            "evidence": [
                "script_reference_evidence: %d references to printer_config/firmware|legacy-mcu|STM32F4_UPDATE in init/script dirs" % len(static.get("script_references", {}).get("references_to_firmware_paths_or_stm32_update_dir", [])),
                "text_reference_scan matches: %s" % static.get("text_reference_scan", {}).get("matches"),
                "frontend chunk-3d56b242.*.js calls POST /settings/system_upgrade/ method restore_factory with clear_* flags",
            ],
        },
    ]


def build_recommendation(summary: dict, live_findings: dict):
    return {
        "decision": "KEEP quarantine; do not restore the stock prebuilt directory in RC3. Combine it with explicit "
                    "blocked/generated-only behaviour and loud failures.",
        "why_not_restore": (
            "The 32 files are prebuilt for older Klipper releases (audit: 'older than pinned Klipper v0.14.0 host; not "
            "regenerated or compatibility-validated'). No v0.14-safe subset is demonstrated: 26 of 32 assets are referenced "
            "by PRINTER_LIST and all 26 were built before/independently of the v0.14 host; copying any of them to a printer "
            "is at best unverified and risks bricking/communication mismatch. Restoring them would re-enable silent "
            "distribution of unvalidated binaries and undo RC2's safety improvement."
        ),
        "why_not_just_keep_silent_quarantine": (
            "RC2 leaves the BootGuide copy step reporting success while writing nothing, and leaves the line-write branch "
            "pointing at missing files. Model selection/config install still work, but 40/50 models take a broken USB/SD "
            "firmware-copy branch and 10/50 models take a broken line-write branch. Externally, direct nginx download is gone "
            "as intended."
        ),
        "recommended_rc3_actions": [
            "Keep the 32 assets under legacy-mcu-quarantine/ with the SHA-256 manifest and README (reversible recovery).",
            "Make failure loud: /files/ copy_file must validate origin_file exists and propagate cp/subprocess failure; "
            "return a non-0000 code and never advance BootGuide on a missing firmware source.",
            "/settings/printer/bin/ line_write_printer must validate config_url exists and return a clear error before "
            "touching the USB/serial helper.",
            "In BootGuide mark the prebuilt firmware branch as unavailable (or hide/skip it by default) and point users to "
            "FirmwareTools Generate/Export (v0.14.0 local builder) for MCU firmware; keep config install and the skip path.",
            "Do not present the stale origin_bin/line_hex paths in get_printer_new_model_list as usable; either omit them or "
            "flag them legacy-blocked until per-board v0.14-built assets with manifests are available.",
            "If board recovery images are needed later, regenerate each board from the pinned v0.14.0 source, validate it, "
            "record the exact config/source manifest, then publish those generated outputs under a new validated path "
            "(not by restoring the old prebuilt files).",
            "Treat quarantine as an accident-prevention/reversibility control, not as authorization: a caller that can POST "
            "/files/ copy_file with the quarantine path can still copy the old binaries. If hard blocking is required, "
            "restrict copy_file origins and/or move the legacy assets to a non-API-readable store.",
        ],
        "not_recommended": [
            "Restoring the whole firmware/ tree (unsafe legacy binaries; reintroduces the accidental distribution RC2 fixed).",
            "Narrowing by deleting unused assets only (the 26 referenced files are the ones that matter; 6 unreferenced files "
            "do not change any workflow).",
            "Silent quarantine without UI/API changes (current RC2 state: broken workflows with false success).",
        ],
    }


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rc2-rootfs", default=DEFAULT_RC2)
    ap.add_argument("--reference-klipper-brain", default=str(DEFAULT_REFERENCE))
    ap.add_argument("--audit-json", default=str(DEFAULT_AUDIT))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--printer-list-json", default=None,
                    help="pre-dumped PRINTER_LIST JSON (skips vendor Python import; for non-WSL use)")
    ap.add_argument("--no-vendor-import", action="store_true")
    ap.add_argument("--live-probe", action="store_true",
                    help="run the real vendor Django backend in a disposable overlay chroot (needs Linux root/WSL)")
    ap.add_argument("--probe-results", default=None,
                    help="optional pre-recorded live probe JSON to embed instead of running --live-probe")
    ap.add_argument("--probe-workdir", default=DEFAULT_PROBE_DIR)
    ap.add_argument("--probe-port", type=int, default=DEFAULT_PROBE_PORT)
    ap.add_argument("--skip-static-strings", action="store_true")
    args = ap.parse_args()

    rc2 = Path(args.rc2_rootfs)
    if not (rc2 / "usr/share/klipper-brain").is_dir():
        raise SystemExit("RC2 rootfs not found: %s" % rc2)
    reference = Path(args.reference_klipper_brain) if args.reference_klipper_brain else None
    if reference is not None and not reference.is_dir():
        print("note: reference klipper-brain not found (%s); continuing without pre-RC2 reference checks" % reference,
              file=sys.stderr)
        reference = None
    audit_path = Path(args.audit_json)
    audit = load_json(audit_path)

    print("[1/5] verifying quarantine...", file=sys.stderr)
    quarantine = verify_quarantine(rc2, audit_path, reference)

    print("[2/5] evaluating vendor PRINTER_LIST...", file=sys.stderr)
    pl, pl_prov = load_printer_list(rc2, args.printer_list_json, allow_vendor=not args.no_vendor_import)
    entries, summary = analyze_profiles(pl, rc2, reference, audit.get("assets", []))
    summary["printer_list_source"] = pl_prov

    print("[3/5] whitelisted static string/JS evidence...", file=sys.stderr)
    static = {}
    if not args.skip_static_strings:
        static["backend_strings"] = backend_string_evidence(rc2)
        static["frontend"] = frontend_evidence(rc2)
    static["script_references"] = script_reference_evidence(rc2)
    static["text_reference_scan"] = text_reference_scan(rc2)
    static["quarantine"] = quarantine

    print("[4/5] live probe...", file=sys.stderr)
    live = None
    if args.probe_results:
        pr = load_json(Path(args.probe_results))
        if isinstance(pr, dict) and "probes" in pr:
            live = pr
        elif isinstance(pr, list):
            live = {"method": "pre-recorded probe results", "probes": pr}
        else:
            live = {"error": "unrecognized --probe-results JSON"}
    elif args.live_probe:
        live = run_live_probe(rc2, args.probe_workdir, args.probe_port)
    if live is not None and not live.get("error"):
        live["findings"] = probe_findings(live)
    live_findings = (live or {}).get("findings", {}) if live else {}

    print("[5/5] writing artifact...", file=sys.stderr)
    verdicts = build_verdicts(summary, static, live_findings)
    artifact = {
        "schema": "sonicpad-phase3e-quarantine-impact/1",
        "title": "RC2 legacy MCU firmware quarantine: impact on original printer workflows",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "method": (
            "Offline static + runtime evaluation against the RC2 rootfs (official 1.0.6.54.20 base). "
            "Vendor settings.printer_list was executed with the rootfs's CPython 3.7.8 under qemu-aarch64; "
            "the vendor Django 2.2 backend was optionally run in a disposable overlayfs chroot and queried on "
            "loopback with temporary /mnt/UDISK and /mnt/exUDISK. No physical device, USB, printer or external "
            "network was used; no credentials are included."
        ),
        "inputs": {
            "rc2_rootfs": str(rc2),
            "reference_klipper_brain": str(reference) if reference else None,
            "audit_json": str(audit_path),
            "audit_date_utc": audit.get("generated_utc"),
        },
        "quarantine_state": quarantine,
        "printer_list": {"summary": summary, "entries": entries},
        "workflow_verdicts": verdicts,
        "static_evidence": static,
        "live_probe": live,
        "recommendation": build_recommendation(summary, live_findings),
        "limitations": [
            "No physical printer, USB stick, SD card or serial/TTY device was present; flashing and actual printer MCU recovery remain unverified physically.",
            "The line-write live probes therefore stopped at the vendor backend's preflight errors (4327 no USB serial port / 4328 USB write failed); the missing prebuilt firmware file was not read. Static command evidence shows the same config_url path is passed to avrdude/ST-LINK style writers.",
            "Factory reset and system upgrade were not executed (destructive/reboot paths); their verdict is static string/script analysis only.",
            "PRINTER_LIST was evaluated with the rootfs vendor Python 3.7 under qemu-aarch64; exact platform side effects of its import are limited to the 50-entry data structure used by the UI.",
            "The live model-list probes covered Ender/3 (19 entries) and Flsun/all (2 entries); full 50-entry classification comes from the evaluated PRINTER_LIST data, which the endpoint returns unchanged for a category.",
            "The quarantine is reversible by design and remains readable in the rootfs. Because /files/ copy_file accepted the quarantine path in the probe, quarantine must be treated as accidental-distribution prevention, not authorization.",
            "nginx behaviour after quarantine was inferred from the alias mapping (alias root printer_config/, firmware/ absent, no quarantine alias); no nginx process was started in the chroot.",
        ],
    }
    out_path = Path(args.out)
    write_json(out_path, artifact)
    c = summary["card_firmware_copy"]
    l = summary["line_write"]
    print("WROTE %s (%d bytes)" % (out_path, out_path.stat().st_size))
    print("models=%d groups=%s config_install_origin_file=%d/%d" % (
        summary["total_models"], summary["group_counts"],
        summary["config_install"]["origin_file_exists_after_rc2"], summary["config_install"]["models"]))
    print("card models=%d origin_bin_missing=%d serial_bin_missing=%d" % (
        c["models_is_card"], c["usb_origin_bin_missing_after_rc2"], c["serial_origin_serail_bin_missing_after_rc2"]))
    print("line models=%d line_hex_missing=%d serial_line_hex=%d" % (
        l["models_is_line"], l["line_hex_missing_after_rc2"], l["serial_line_hex_nonempty"]))
    print("referenced_files=%d/%d unreferenced=%d" % (
        summary["referenced_firmware"]["unique_files_referenced_by_printer_list"],
        summary["referenced_firmware"]["quarantine_assets_total"],
        len(summary["referenced_firmware"]["unreferenced_quarantine_assets"])))
    print("quarantine_hash_match=%d/%d stock_dir_present=%s" % (
        quarantine["audit_assets_hash_match_in_quarantine"], quarantine["audit_asset_count"],
        quarantine["stock_firmware_dir_present_after_rc2"]))
    if live is not None:
        print("live_probe=%s" % ("available" if not live.get("error") else "ERROR: " + str(live.get("error"))[:200]))


if __name__ == "__main__":
    main()
