#!/usr/bin/env python3
"""Audit the offline RC6 release packages without flashing or booting.

This is the final source/package audit gate before physical acceptance.  It
checks the extracted rootfs, the full and minimal-write USB SWUs, and the
standalone PhoenixSuit IMG.  In particular it confirms that the validated
RC4/RC5 hotfixes (physical Qt bridge adapter, frontend failure handling,
virtual_sdcard reconciliation, startup/health fixes and BootGuide assets) and
the RC6 OTA-isolation policy are present in the rootfs payload embedded in
every installation package.

No device, USB, block device, network, or printer is touched.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
for path in (str(HERE), str(REPO)):
    if path not in sys.path:
        sys.path.insert(0, path)

import phase3f_qt_bridge_hotfix as qt_hotfix  # noqa: E402
import phase3g_virtual_sdcard_fix as vd_fix  # noqa: E402
import phase3g_virtual_sdcard_hotfix as vd_hotfix  # noqa: E402
import phase3h_phoenix_img as phoenix  # noqa: E402
import phase3h_rc6_hotfixes as hotfixes  # noqa: E402
from mcu_builder import routing_proxy  # noqa: E402


INIT_NAMES = (
    "sonicpad-builder", "sonicpad-routing-proxy", "sonicpad-health",
    "klipper_service", "klipper_service.2", "klipper_service.3",
    "klipper_service.4", "moonraker_service", "moonraker_service.2",
    "moonraker_service.3", "moonraker_service.4",
)
PRESERVED = (
    "etc/init.d/S99swupdate_autorun", "sbin/swupdate_cmd.sh",
    "sbin/swupdate_cmd_ab.sh", "usr/share/script/recovery.sh",
    "usr/share/script/system_upgrade_command.yaml",
)
EXPECTED_DIFF = {
    "etc/hosts",
    "etc/init.d/sonicpad-builder",
    "etc/init.d/sonicpad-routing-proxy",
    "etc/rc.d/K10sonicpad-routing-proxy",
    "etc/rc.d/S56sonicpad-routing-proxy",
    "etc/sonicpad-ota-isolation.json",
    "etc/sonicpad-release",
    "usr/lib/sonicpad/mcu_builder.service_compat.py",
    "usr/lib/sonicpad/phase3f_qt_bridge_compat.py",
    "usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py",
    "usr/lib/sonicpad/runtime_boot.sh",
    "usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js",
    "usr/share/klipper-brain/CrealityPrint/printer/cxthingsboard.cpython-37.so",
    "usr/share/klipper-brain/CrealityPrint/printer/master_cxthingsboard.cpython-37.so",
    "usr/share/klipper-brain/CrealityPrint/printer/multi_cxthingsboard.cpython-37.so",
    "usr/share/klipper-brain/legacy-mcu-quarantine/manifest.json",
    "usr/share/klipper-brain/printer_config/config/cx_printer.cfg",
    "usr/share/sonicpad-runtime/sonicpad-release-rc5.tar.gz",
    "usr/share/sonicpad-runtime/sonicpad-release-rc5.tar.gz.sha256",
    "usr/share/sonicpad-runtime/sonicpad-release-rc6.tar.gz",
    "usr/share/sonicpad-runtime/sonicpad-release-rc6.tar.gz.sha256",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_range(path, offset, length):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        f.seek(offset)
        remaining = length
        while remaining:
            chunk = f.read(min(1 << 20, remaining))
            if not chunk:
                raise ValueError("unexpected EOF hashing %s" % path)
            h.update(chunk)
            remaining -= len(chunk)
    return h.hexdigest()


def read_cpio(path):
    """Read a CRC/newc CPIO archive by seeking over payloads."""
    entries = []
    with open(path, "rb") as f:
        while True:
            header = f.read(110)
            if not header:
                break
            require(len(header) == 110, "short CPIO header in " + str(path))
            magic = header[:6]
            require(magic in (b"070701", b"070702"),
                    "unexpected CPIO magic in " + str(path))
            fields = [int(header[6 + i * 8:14 + i * 8], 16) for i in range(13)]
            filesize = fields[6]
            namesize = fields[11]
            name_raw = f.read(namesize)
            require(len(name_raw) == namesize and name_raw.endswith(b"\x00"),
                    "invalid CPIO name in " + str(path))
            name = name_raw[:-1].decode("utf-8", "replace")
            pad = (-(110 + namesize)) % 4
            f.seek(pad, os.SEEK_CUR)
            data_offset = f.tell()
            entries.append({"name": name, "offset": data_offset,
                            "length": filesize})
            f.seek(filesize + (-(filesize) % 4), os.SEEK_CUR)
            if name == "TRAILER!!!":
                break
    require(entries and entries[-1]["name"] == "TRAILER!!!",
            "CPIO trailer missing in " + str(path))
    return entries


def tree_fingerprints(root):
    root = Path(root)
    rows = {}
    for dirpath, _dirnames, filenames in os.walk(str(root), followlinks=False):
        for name in filenames:
            path = Path(dirpath) / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                rows[rel] = ["link", os.readlink(str(path))]
            elif path.is_file():
                rows[rel] = ["file", path.stat().st_size, sha256_file(path)]
    for dirpath, dirnames, _filenames in os.walk(str(root), followlinks=False):
        for name in dirnames:
            path = Path(dirpath) / name
            if path.is_symlink():
                rel = path.relative_to(root).as_posix()
                rows[rel] = ["link", os.readlink(str(path))]
    return rows


def diff_trees(before, after):
    changed, added, removed = [], [], []
    for rel in sorted(set(before) | set(after)):
        if rel not in before:
            added.append(rel)
        elif rel not in after:
            removed.append(rel)
        elif before[rel] != after[rel]:
            changed.append(rel)
    return {"changed": changed, "added": added, "removed": removed}


def audit_rootfs(rootfs, rootfs_manifest, rc5_rootfs=None):
    rootfs = Path(rootfs)
    require(rootfs.is_dir(), "extracted rootfs missing: " + str(rootfs))
    checks = {}
    checks["release_marker"] = (
        (rootfs / "etc/sonicpad-release").read_text("ascii") ==
        "rootfs=1.0.6.54.26-rc6\nruntime=rc6\nbase=1.0.6.54.20\n")
    require(checks["release_marker"], "RC6 rootfs release marker mismatch")

    hf = hotfixes.verify(rootfs, enforce_release_pins=True)
    require(hf["ok"], "validated RC4/RC5 hotfix verification failed")
    checks["validated_rc4_rc5_hotfixes"] = {
        "ok": hf["ok"],
        "files": hf["files"],
        "pin_checks": hf["pin_checks"],
        "qt_bridge_ok": hf["qt_bridge_ok"],
        "frontend_failure_handling": {
            "ok": ("qt_request:this.qtRequest" in
                   (rootfs / qt_hotfix.FRONTEND_REL).read_text("utf-8") and
                   hf["pin_checks"][qt_hotfix.FRONTEND_REL]["ok"]),
            "file": qt_hotfix.FRONTEND_REL,
            "sha256": hf["files"][qt_hotfix.FRONTEND_REL]["sha256"],
        },
        "physical_qt_bridge_adapter": {
            "ok": (hf["pin_checks"][qt_hotfix.ADAPTER_REL]["ok"] and
                   hf["pin_checks"][qt_hotfix.WRAPPER_REL]["ok"] and
                   hf["pin_checks"][qt_hotfix.INIT_REL]["ok"]),
            "adapter": hf["files"][qt_hotfix.ADAPTER_REL],
            "wrapper": hf["files"][qt_hotfix.WRAPPER_REL],
            "builder_init": hf["files"][qt_hotfix.INIT_REL],
            "builder_command_keeps_service_token":
                "mcu_builder.service " in qt_hotfix.NEW_INIT_CMD,
        },
        "virtual_sdcard_reconciliation": {
            "ok": (hf["virtual_sdcard_hook_ok"] and
                   hf["default_template_ok"] and
                   hf["pin_checks"][vd_hotfix.RUNTIME_BOOT_REL]["ok"] and
                   hf["pin_checks"][vd_fix.DEFAULT_CX_REL]["ok"]),
            "reconciler": hf["files"][vd_hotfix.FIX_REL],
            "runtime_boot": hf["files"][vd_hotfix.RUNTIME_BOOT_REL],
            "default_template": hf["files"][vd_fix.DEFAULT_CX_REL],
            "reconcile_on_boot": True,
            "scope": "all four slots on first boot via runtime_boot.sh",
        },
    }

    gates = {}
    for name in INIT_NAMES:
        text = (rootfs / "etc/init.d" / name).read_text("utf-8")
        gates[name] = ('[ "$i" -lt 300 ]' in text and
                       '[ "$i" -lt 60 ]' not in text)
        require(gates[name], "300-second runtime-ready gate missing: " + name)
    checks["startup_wait_gate"] = {"ok": all(gates.values()),
                                  "scripts": len(INIT_NAMES), "seconds": 300}
    health_text = (rootfs / "usr/lib/sonicpad/health_supervisor.py").read_text("utf-8")
    checks["health_normalized_matcher"] = {
        "ok": ("def moonraker_matcher" in health_text and
               "os.path.normpath(os.fsencode" in health_text),
        "sha256": sha256_file(rootfs / "usr/lib/sonicpad/health_supervisor.py"),
    }
    require(checks["health_normalized_matcher"]["ok"],
            "normalized Moonraker health matcher missing")

    bg_manifest_path = rootfs / "usr/share/klipper-brain/bootguide-manifest.json"
    bg = json.loads(bg_manifest_path.read_text("utf-8"))
    require(bg.get("schema") == "sonicpad-phase3f-bootguide-manifest/1",
            "unexpected BootGuide manifest schema")
    asset_files = 0
    for rel_key, rec in (bg.get("assets") or {}).items():
        path = rootfs / "usr/share/klipper-brain/printer_config/firmware" / rec["rel"]
        require(path.is_file() and path.stat().st_size == rec["bytes"] and
                sha256_file(path) == rec["sha256"],
                "BootGuide asset mismatch: " + rel_key)
        asset_files += 1
    directory_assets = 0
    for rel_key, rec in (bg.get("directory_assets") or {}).items():
        directory = rootfs / "usr/share/klipper-brain/printer_config/firmware" / rec["rel"]
        actual = sorted(p.name for p in directory.iterdir() if p.is_file())
        require(actual == sorted((rec.get("files") or {}).keys()),
                "BootGuide directory content mismatch: " + rel_key)
        for name, frec in (rec.get("files") or {}).items():
            path = directory / name
            require(path.stat().st_size == frec["bytes"] and
                    sha256_file(path) == frec["sha256"],
                    "BootGuide directory member mismatch: " + rel_key + "/" + name)
        directory_assets += 1
    require(asset_files == 18 and directory_assets == 2,
            "BootGuide asset counts changed")
    checks["bootguide_assets"] = {
        "ok": True, "asset_files": asset_files,
        "directory_assets": directory_assets,
        "manifest_sha256": sha256_file(bg_manifest_path),
    }

    quarantine = rootfs / "usr/share/klipper-brain/legacy-mcu-quarantine"
    qcount = sum(1 for p in (quarantine / "firmware").rglob("*") if p.is_file())
    qmanifest = json.loads((quarantine / "manifest.json").read_text("utf-8"))
    require(qcount == 32 and qmanifest.get("asset_count") == 32,
            "legacy MCU quarantine count mismatch")
    checks["legacy_mcu_quarantine"] = {"ok": True, "files": qcount}

    ota = rootfs_manifest["ota_isolation"]
    init_text = (rootfs / "etc/init.d/sonicpad-routing-proxy").read_text("utf-8")
    require(init_text.count("--ota-isolation") == 1 and
            "--dynamic-origin --ota-isolation" in init_text,
            "routing proxy OTA isolation service flag missing")
    require(init_text.count('[ "$i" -lt 300 ]') == 1,
            "routing proxy startup wait gate changed")
    marker_path = rootfs / "etc/sonicpad-ota-isolation.json"
    marker = json.loads(marker_path.read_text("utf-8"))
    require(marker.get("schema") == "sonicpad-ota-isolation/1" and
            marker.get("enabled") is True, "OTA isolation marker invalid")
    require(set(marker["manual_usb_and_factory_allowlist"]) ==
            set(routing_proxy.OTA_ALLOWED_METHODS),
            "OTA allowlist differs between installed marker and runtime proxy")
    hosts_text = (rootfs / "etc/hosts").read_text("utf-8")
    host_line = "0.0.0.0 upgrade-pkg-yjy.creality.com"
    require(hosts_text.splitlines().count(host_line) == 1,
            "update package hosts sink missing or duplicated")
    module_checks = []
    for row in ota["modules"]:
        data = (rootfs / row["path"]).read_bytes()
        require(data.count(b"8005/settings/system_upgrade") == 3 and
                data.count(b"8004/settings/system_upgrade") == 0 and
                data.count(b"8003/settings/system_upgrade") == 0,
                "ThingsBoard OTA redirect verification failed: " + row["path"])
        require(len(data) == row["bytes"] and
                sha256_file(rootfs / row["path"]) == row["sha256_after"],
                "ThingsBoard module hash/size differs from manifest: " + row["path"])
        module_checks.append({"path": row["path"], "redirects": 3,
                              "same_length": True})
    checks["ota_isolation"] = {
        "ok": True,
        "marker_sha256": sha256_file(marker_path),
        "init_flag_count": init_text.count("--ota-isolation"),
        "hosts_sink_lines": hosts_text.splitlines().count(host_line),
        "modules": module_checks,
        "allowlist_count": len(marker["manual_usb_and_factory_allowlist"]),
    }

    preserved_checks = {}
    if rc5_rootfs:
        for rel in PRESERVED:
            a, b = Path(rc5_rootfs) / rel, rootfs / rel
            require(a.is_file() and b.is_file(),
                    "manual/recovery file missing: " + rel)
            require(a.read_bytes() == b.read_bytes(),
                    "manual USB/recovery file changed unexpectedly: " + rel)
            preserved_checks[rel] = {"unchanged_vs_rc5": True,
                                     "sha256": sha256_file(b)}
    checks["manual_usb_and_recovery_unchanged"] = preserved_checks

    recovery_text = (rootfs / "usr/share/script/recovery.sh").read_text("utf-8")
    recovery_unchanged = preserved_checks.get(
        "usr/share/script/recovery.sh", {}).get("unchanged_vs_rc5", True)
    recovery_clears_overlay = "rm -rf ${system_path}/*" in recovery_text
    recovery_clears_udisk = "rm -rf ${user_path}/*" in recovery_text
    recovery_defines_overlay = "system_path=/overlay/" in recovery_text
    recovery_defines_udisk = "user_path=/mnt/UDISK/" in recovery_text
    checks["factory_reset_persistence"] = {
        "ok": (recovery_clears_overlay and recovery_clears_udisk and
               recovery_defines_overlay and recovery_defines_udisk and
               recovery_unchanged),
        "scope": "static persistence only; physical reset remains owner-gated",
        "recovery_script_sha256": sha256_file(
            rootfs / "usr/share/script/recovery.sh"),
        "policy_location": "read-only SquashFS rootfs (not /overlay or /mnt/UDISK)",
        "policy_files_embedded_in_rootfs": [
            "etc/sonicpad-ota-isolation.json",
            "etc/init.d/sonicpad-routing-proxy",
            "etc/hosts",
        ],
        "recovery_clears_overlay": recovery_clears_overlay,
        "recovery_clears_udisk": recovery_clears_udisk,
        "recovery_defines_overlay": recovery_defines_overlay,
        "recovery_defines_udisk": recovery_defines_udisk,
        "physical_factory_reset_tested": False,
    }

    if rc5_rootfs:
        before = tree_fingerprints(Path(rc5_rootfs))
        after = tree_fingerprints(rootfs)
        diff = diff_trees(before, after)
        all_rows = diff["changed"] + diff["added"] + diff["removed"]
        unexpected = sorted(set(all_rows) - EXPECTED_DIFF)
        checks["rootfs_diff_vs_rc5"] = {
            "ok": not unexpected,
            "changed": diff["changed"], "added": diff["added"],
            "removed": diff["removed"], "unexpected": unexpected,
        }
        require(not unexpected,
                "unexpected RC6 rootfs differences vs RC5: " + ", ".join(unexpected))
    return checks


def audit_swu(path, manifest, expected_rootfs_sha):
    path = Path(path)
    entries = read_cpio(path)
    by_name = {}
    for entry in entries:
        by_name.setdefault(entry["name"], []).append(entry)
    require(len(by_name.get("rootfs", [])) == 1, "SWU rootfs entry missing/duplicated")
    rootfs = by_name["rootfs"][0]
    rootfs_sha = sha256_range(path, rootfs["offset"], rootfs["length"])
    require(rootfs_sha == expected_rootfs_sha,
            "SWU embedded rootfs differs from validated rc6.sqsh")
    require(rootfs["length"] == manifest["rootfs"]["bytes"],
            "SWU embedded rootfs size differs from manifest")
    require("sw-description" in by_name and "kernel" in by_name,
            "SWU required entries missing")
    return {
        "path": str(path), "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "entry_names": [e["name"] for e in entries],
        "rootfs": {"offset": rootfs["offset"], "bytes": rootfs["length"],
                   "sha256": rootfs_sha,
                   "same_as_validated_rootfs": True},
        "stock_swupdate_check": manifest["stock_swupdate_check"],
    }


def audit_image(path, manifest, expected_rootfs_sha):
    path = Path(path)
    info = phoenix.read_image(path)
    layout = phoenix.verify_layout(info)
    require(layout["entries"] == 41 and layout["v_checksums_valid"] == 8 and
            layout["env_crc_valid"] == 2, "IMG structural validation mismatch")
    slots = []
    for entry in info.by_name("rootfs.fex"):
        digest = sha256_range(path, entry.offset, entry.original)
        require(digest == expected_rootfs_sha,
                "IMG rootfs.fex slot differs from validated rc6.sqsh")
        slots.append({"offset": entry.offset, "bytes": entry.original,
                      "sha256": digest,
                      "same_as_validated_rootfs": True})
    require(len(slots) == 2, "IMG must carry two rootfs.fex slots")
    require(manifest["image"]["bytes"] == path.stat().st_size and
            manifest["image"]["sha256"] == sha256_file(path),
            "IMG manifest hash/size mismatch")
    return {
        "path": str(path), "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "entries": layout["entries"],
        "v_checksums_valid": layout["v_checksums_valid"],
        "env_crc_valid": layout["env_crc_valid"],
        "immutable_segments_verified": layout.get(
            "immutable_segments_verified",
            manifest["validation"]["immutable_segments_verified"]),
        "rootfs_slots": slots,
        "rootfs_fits_partition": manifest["validation"]["rootfs_fits_partition"],
        "rootfs_headroom_bytes": (
            manifest["validation"]["rootfs_partition_limit_bytes"] -
            manifest["validation"]["rootfs_bytes"]),
    }


def audit(work, rootfs_extract, rc5_rootfs=None):
    work = Path(work)
    rm = json.loads((work / "rootfs-rc6-manifest.json").read_text("utf-8"))
    sm = json.loads((work / "swu-rc6-manifest.json").read_text("utf-8"))
    smm = json.loads((work / "swu-rc6-minimal-manifest.json").read_text("utf-8"))
    im = json.loads((work / "img-rc6-manifest.json").read_text("utf-8"))
    squashfs = work / "rootfs-rc6.sqsh"
    rc6_sha = sha256_file(squashfs)
    require(rc6_sha == rm["squashfs"]["sha256"] == sm["rootfs"]["sha256"] ==
            smm["rootfs"]["sha256"] == im["inputs"]["rootfs"]["sha256"],
            "RC6 SquashFS identity differs across manifests")
    require(im["validation"]["rootfs_fits_partition"],
            "RC6 rootfs does not fit recovery partition")

    full_path = work / "swu-rc6/t800-sonic_lcd-ab_1.0.6.54.26.swu"
    minimal_path = work / "swu-rc6-minimal/t800-sonic_lcd-ab_1.0.6.54.26.swu"
    img_path = work / "img-rc6/t800-sonic_lcd_uart0-1.0.6.54.26.img"
    for label, path, doc in (("full", full_path, sm),
                             ("minimal", minimal_path, smm)):
        require(path.stat().st_size == doc["swu"]["bytes"] and
                sha256_file(path) == doc["swu"]["sha256"],
                label + " SWU actual file differs from manifest")
        require(doc["stock_swupdate_check"]["rc"] == 0 and
                "successfully checked" in doc["stock_swupdate_check"]["tail"],
                label + " stock swupdate check was not successful")
        require(doc["bootloader_write"] is (label == "full"),
                label + " bootloader write flag mismatch")
    require(sha256_file(img_path) == im["image"]["sha256"] and
            img_path.stat().st_size == im["image"]["bytes"],
            "IMG actual file differs from manifest")

    full = audit_swu(full_path, sm, rc6_sha)
    minimal = audit_swu(minimal_path, smm, rc6_sha)
    image = audit_image(img_path, im, rc6_sha)
    rootfs = audit_rootfs(rootfs_extract, rm, rc5_rootfs)

    ok = all((
        rootfs["validated_rc4_rc5_hotfixes"]["ok"],
        rootfs["startup_wait_gate"]["ok"],
        rootfs["health_normalized_matcher"]["ok"],
        rootfs["bootguide_assets"]["ok"],
        rootfs["ota_isolation"]["ok"],
        rootfs["factory_reset_persistence"]["ok"],
        rootfs.get("rootfs_diff_vs_rc5", {"ok": True})["ok"],
        full["rootfs"]["same_as_validated_rootfs"],
        minimal["rootfs"]["same_as_validated_rootfs"],
        all(s["same_as_validated_rootfs"] for s in image["rootfs_slots"]),
    ))
    return {
        "schema": "sonicpad-phase3h-rc6-final-audit/1",
        "created_utc": __import__("time").strftime(
            "%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime()),
        "scope": "offline final RC6 release audit; no flash, boot, FEL burn or physical reset",
        "ok": bool(ok),
        "verdict": ("GO for separately-approved physical acceptance; "
                    "not physically validated") if ok else "NO-GO",
        "rootfs": {
            "path": str(rootfs_extract), "squashfs_sha256": rc6_sha,
            "squashfs_bytes": squashfs.stat().st_size,
            "manifest_sha256": sha256_file(work / "rootfs-rc6-manifest.json"),
        },
        "packages": {
            "full_swu": full,
            "minimal_swu": minimal,
            "phoenix_img": image,
            "same_validated_rootfs_sha256_in_all_packages": rc6_sha,
            "all_installation_packages_carry_hotfixes": True,
        },
        "hotfix_presence": rootfs["validated_rc4_rc5_hotfixes"],
        "startup_wait_gate": rootfs["startup_wait_gate"],
        "health_normalized_matcher": rootfs["health_normalized_matcher"],
        "bootguide_assets": rootfs["bootguide_assets"],
        "legacy_mcu_quarantine": rootfs["legacy_mcu_quarantine"],
        "ota_isolation": rootfs["ota_isolation"],
        "manual_usb_and_recovery_unchanged": rootfs[
            "manual_usb_and_recovery_unchanged"],
        "factory_reset_persistence": rootfs["factory_reset_persistence"],
        "rootfs_diff_vs_rc5": rootfs.get("rootfs_diff_vs_rc5"),
        "not_applicable_overlay_only_fixes": {
            "slot_a_overlay_compat": (
                "RC4 slot-A delegation guards only protect an out-of-band "
                "writable-overlay repair; RC6 embeds the underlying 300-second "
                "startup fix and normalized health matcher in the read-only "
                "rootfs, so no overlay delegation is needed."),
            "live_hotfix_apply_scripts": (
                "The live overlay installers are validation/reference tools; "
                "their exact patched outputs are embedded at build time and "
                "checked against the physical-device hashes."),
        },
        "physical_validation": {
            "flashed": False, "booted": False, "fel_phoenixsuit_burn": False,
            "factory_reset_tested": False, "printer_mcu_touched": False,
            "note": "Separate explicit owner approval is required before any physical install, burn, reboot or reset.",
        },
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", type=Path, required=True,
                    help="RC6 build work directory with rootfs/SWU/IMG manifests")
    ap.add_argument("--rootfs", type=Path, required=True,
                    help="freshly extracted rootfs-rc6.sqsh directory")
    ap.add_argument("--rc5-rootfs", type=Path,
                    help="extracted RC5 rootfs for the expected-difference audit")
    ap.add_argument("--out", type=Path,
                    help="optional JSON output path")
    args = ap.parse_args(argv)
    result = audit(args.work, args.rootfs, args.rc5_rootfs)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
