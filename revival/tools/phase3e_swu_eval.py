#!/usr/bin/env python3
"""Evaluate a vendor-compatible minimal-write SonicPad SWU candidate.

This is an OFFLINE evaluation only. It derives a descriptor from the official
1.0.6.54.20 sw-description with the two awuboot image entries removed while
leaving kernel/rootfs targets and all bootenv writes intact, packages it with
a disposable candidate rootfs, generates config.ini through the stock Creality
plugin, and runs stock swupdate --check in a chroot. It never writes a device,
USB, or bootloader and never modifies official inputs.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import phase3_swu as swu  # noqa: E402

UBOOT_ENTRY = re.compile(
    r',\s*\{\s*filename\s*=\s*"uboot"\s*;\s*type\s*=\s*"awuboot"\s*;\s*\}'
    r'\s*(?:/\*.*?\*/)?', re.S)


def sha(path, algo="sha256"):
    return swu.digest(path, algo)


def minimal_descriptor(text, version):
    require = swu.require
    require(text.count("1.0.6.54.20") == 3, "unexpected official version count")
    count = len(UBOOT_ENTRY.findall(text))
    require(count == 2, "expected exactly two awuboot image entries, got %d" % count)
    out = UBOOT_ENTRY.sub("", text)
    out = out.replace("1.0.6.54.20", version)
    out = out.replace("Firmware update for Tina Project",
                      "SonicPad Revival RC3 minimal-write update (base 1.0.6.54.20; no U-Boot write)")
    # Descriptor-level structural checks: no awuboot image remains, but both
    # branch bootenv blocks (including boot/root partition selection) remain.
    require("awuboot" not in out, "awuboot image entry still present")
    require(out.count("now_A_next_B") == 1 and out.count("now_B_next_A") == 1,
            "A/B branch names changed")
    require(out.count('value = "bootB"') == 1 and out.count('value = "rootfsB"') == 1,
            "B-slot bootenv changed")
    require(out.count('value = "bootA"') == 1 and out.count('value = "rootfsA"') == 1,
            "A-slot bootenv changed")
    require(out.count("swu_next") == 2 and out.count('value = "reboot"') == 2,
            "reboot bootenv changed")
    return out, count


def write_swu(work, desc_text, kernel, rootfs, version):
    require = swu.require
    swu_name = "t800-sonic_lcd-ab_%s.swu" % version
    swu_path = work / swu_name
    with tempfile.TemporaryDirectory(prefix="phase3e-swu-") as tmp:
        t = Path(tmp)
        (t / "sw-description").write_text(desc_text, encoding="utf-8")
        shutil.copy2(kernel, t / "kernel")
        shutil.copy2(rootfs, t / "rootfs")
        for p, mode in (("sw-description", 0o644), ("kernel", 0o755),
                        ("rootfs", 0o755)):
            (t / p).chmod(mode)
        md5_lines = []
        for p in ("sw-description", "kernel", "rootfs"):
            md5_lines.append("%s  %s" % (sha(t / p, "md5"), p))
        (t / "cpio_item_md5").write_text("\n".join(md5_lines) + "\n", encoding="ascii")
        files = b"sw-description\nkernel\nrootfs\ncpio_item_md5\n"
        with open(swu_path, "wb") as out:
            proc = subprocess.run(["cpio", "-o", "-H", "crc", "--quiet"],
                                  cwd=str(t), input=files, stdout=out,
                                  stderr=subprocess.PIPE)
        require(proc.returncode == 0, "cpio failed: " + proc.stderr.decode("utf-8", "replace")[-500:])
    return swu_path, swu_name


def stock_check(official_rootfs, outdir, swu_name):
    target = official_rootfs / "tmp/phase3e-swu-check"
    target.mkdir(parents=True, exist_ok=True)
    mounted = False
    try:
        rc, out = swu.run(["mount", "--bind", str(outdir), str(target)])
        if rc != 0:
            raise RuntimeError("bind mount for stock swupdate check failed: " + out[-500:])
        mounted = True
        rc, out = swu.run(["chroot", str(official_rootfs), "/sbin/swupdate",
                           "-c", "-i", "/tmp/phase3e-swu-check/" + swu_name, "-l", "5"])
        clean = "".join(c if c.isprintable() or c in "\n\t" else " " for c in out)
        lines = clean.splitlines()
        interesting = [ln for ln in lines if any(k in ln for k in (
            "successfully checked", "get_common_fields", "Found file:", "filename ",
            "parse_bootloader", "error", "ERROR", "ERROR:", "uboot"))]
        result = {
            "rc": rc,
            "success": rc == 0 and "successfully checked" in clean,
            "version_line": next((ln.strip() for ln in lines if "Version " in ln), ""),
            "description_line": next((ln.strip() for ln in lines if "Description " in ln), ""),
            "file_lines": [ln.strip() for ln in interesting if "Found file:" in ln or "filename " in ln][:20],
            "tail": "\n".join(lines[-8:])[:1200],
        }
        swu.require(result["success"], "stock swupdate --check failed: " + result["tail"])
        return result
    finally:
        if mounted:
            swu.run(["umount", str(target)])
        shutil.rmtree(target, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--official-swu-dir", type=Path,
                    default=Path("/mnt/h/Ai projects/SonicPad/artifacts/firmware/extract-1.0.6.54.20/swu"))
    ap.add_argument("--official-rootfs", type=Path,
                    default=Path("/root/phase2/official-1.0.6.54.20"))
    ap.add_argument("--rootfs-sqsh", type=Path,
                    default=Path("/mnt/h/Ai projects/SonicPad/artifacts/phase3c/private/rc2/rc2.sqsh"),
                    help="disposable candidate rootfs used only for descriptor check")
    ap.add_argument("--work", type=Path, default=Path("/root/phase3e-swu-eval"))
    ap.add_argument("--version", default="1.0.6.54.23")
    ap.add_argument("--evidence", type=Path)
    args = ap.parse_args(argv)
    official = args.official_swu_dir.resolve()
    rootfs = args.rootfs_sqsh.resolve()
    official_rootfs = args.official_rootfs.resolve()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    desc_src = official / "sw-description"
    desc_text = desc_src.read_text(encoding="utf-8")
    minimal, removed = minimal_descriptor(desc_text, args.version)
    swu_path, swu_name = write_swu(work, minimal, official / "kernel", rootfs, args.version)
    timestamp = time.strftime("%Y%m%d%H%M%S", time.gmtime())
    meta = {"version": int(timestamp), "hash": sha(swu_path, "md5"),
            "type": "whole_machine", "file": swu_name}
    cfg_text, cfg_check = swu.vendor_config(official_rootfs, meta)
    cfg_path = work / "config.ini"
    cfg_path.write_text(cfg_text, encoding="utf-8")
    check = stock_check(official_rootfs, work, swu_name)
    evidence = {
        "schema": "sonicpad-phase3e-swu-minimal-eval/1",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "scope": "offline evaluation; no device, USB, bootloader write or physical boot",
        "candidate": {
            "version": args.version,
            "descriptor_sha256": hashlib.sha256(minimal.encode("utf-8")).hexdigest(),
            "removed_awuboot_entries": removed,
            "uboot_included": False,
            "kernel_included": True,
            "rootfs_included": True,
            "kernel_sha256": sha(official / "kernel"),
            "rootfs_sha256": sha(rootfs),
            "swu_bytes": swu_path.stat().st_size,
            "swu_sha256": sha(swu_path),
            "swu_md5": sha(swu_path, "md5"),
            "config_ini_sha256": sha(cfg_path),
            "config_metadata_roundtrip": cfg_check.get("decoded") == meta,
        },
        "vendor_script_model": {
            "swupdate_cmd_ab.sh": "reads fw_printenv boot_partition; bootA -> -e stable,now_A_next_B; bootB -> -e stable,now_B_next_A",
            "swupdate_cmd.sh": "runs swupdate -v ... -e \"$swu_software,$swu_mode\"; swu_next=reboot causes reboot -f after update",
            "descriptor_bootenv": "both A/B branches retain boot_partition, root_partition, systemAB_next, swu_version, build_type, swu_next; uboot/awuboot only removed from images",
        },
        "stock_swupdate_check": check,
        "verdict": {
            "status": "CONDITIONAL-GO",
            "meaning": "descriptor is accepted by stock swupdate --check and removes the U-Boot image write while preserving A/B bootenv selection",
            "conditions": [
                "install candidate only from the known-good official 54.20 stock slot (B), which already carries official U-Boot 54.20; do not use to change bootloader state from an unknown bootloader",
                "physical acceptance must confirm that swupdate core applies bootenv (boot_partition/root_partition/swu_version) without the awuboot image entry; no physical execution has been performed",
                "keep the full vendor-descriptor SWU available as fallback; no automatic boot fallback exists",
            ],
            "not_proven": ["physical swupdate run", "post-update boot", "bootenv commit semantics on the actual device"],
        },
        "limits": [
            "Stock --check validates cpio integrity and descriptor parsing, not device-side env application or boot.",
            "The candidate rootfs here is the preserved RC2 image used as a stand-in; RC3 assembly uses the final RC3 rootfs.",
        ],
        "private_artifacts": {"work": str(work), "swu": str(swu_path), "config_ini": str(cfg_path)},
    }
    if args.evidence:
        args.evidence.parent.mkdir(parents=True, exist_ok=True)
        args.evidence.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
