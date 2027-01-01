#!/usr/bin/env python3
"""Build and validate an offline SonicPad USB SWU candidate using stock tools.

The SquashFS is the RC1 rootfs; official 1.0.6.54.20 kernel and U-Boot images
are retained unchanged. config.ini is generated and verified through the stock
Creality secret plugin, and the completed SWU is checked with the stock
swupdate --check tool in a disposable official-rootfs chroot.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import re

OFFICIAL_KERNEL_SHA = "f2c44754c5ebe646f490d2084596ad8ce757bedaa8e83b33735e809fd91f54f9"
OFFICIAL_UBOOT_SHA = "75cafea0a6ad175bbda7cf9521634460adc5a3dee107f91dfba4e780f6fa4b8e"
AWUBOOT_ENTRY = re.compile(
    r',\s*\{\s*filename\s*=\s*"uboot"\s*;\s*type\s*=\s*"awuboot"\s*;\s*\}'
    r'\s*(?:/\*.*?\*/)?', re.S)


def slot_effects(desc_text, version):
    """Derive machine-checked slot targets from the generated descriptor.

    The stock updater writes the inactive slot and switches to it; there is
    no automatic boot fallback.  Making that vendor behavior explicit in every
    manifest prevents acceptance docs from promising preservation that the
    descriptor cannot provide.
    """
    out = {"schema": "sonicpad-swu-slot-effects/1",
           "source": "generated sw-description branches and bootenv values",
           "automatic_boot_fallback": False,
           "legacy_slot_a_preserved_from_bootB": False,
           "from_boot": {}}
    for source, branch, target in (("A", "now_A_next_B", "B"),
                                    ("B", "now_B_next_A", "A")):
        rx = re.compile(r"\b" + branch + r"\s*=\s*\{(.*?)\n\s{8}\};", re.S)
        m = rx.search(desc_text)
        require(m is not None, "missing SWU branch " + branch)
        body = m.group(1)
        devices = re.findall(
            r'filename\s*=\s*"([^"]+)"[^}]*?device\s*=\s*"([^"]+)"', body, re.S)
        boot_dev = [d for n, d in devices if n == "kernel"]
        root_dev = [d for n, d in devices if n == "rootfs"]
        require(boot_dev == ["/dev/by-name/boot" + target] and
                root_dev == ["/dev/by-name/rootfs" + target],
                "unexpected slot targets in " + branch)
        env = dict(re.findall(
            r'name\s*=\s*"([^"]+)"\s*;\s*value\s*=\s*"([^"]*)"', body))
        require(env.get("boot_partition") == "boot" + target and
                env.get("root_partition") == "rootfs" + target and
                env.get("systemAB_next") == target and
                env.get("swu_version") == version and
                env.get("swu_next") == "reboot" and env.get("swu_mode") == "",
                "unexpected bootenv in " + branch)
        out["from_boot"][source] = {
            "branch": branch,
            "target_slot": target,
            "untouched_slot": source,
            "writes_boot": boot_dev[0],
            "writes_rootfs": root_dev[0],
            "writes_uboot": 'filename = "uboot"' in body or 'filename="uboot"' in body,
            "boot_partition_after": env["boot_partition"],
            "root_partition_after": env["root_partition"],
            "systemAB_next_after": env["systemAB_next"],
            "active_root_after": "mmcblk0p7" if target == "A" else "mmcblk0p8",
            "previous_project_release_slot": source,
            "note": ("overwrites slot A; prior slot-A contents are not recoverable "
                     "by an automatic fallback" if target == "A" else
                     "overwrites slot B with the new release; slot A retains the prior release"),
        }
    return out


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path, algo="sha256"):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(args, **kwargs):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kwargs)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def vendor_config(official_rootfs, meta):
    """Generate config.ini and validate its decrypted JSON with stock plugin."""
    script = r'''
import sys, json
sys.path.insert(0, "/usr/share/klipper-brain/CrealityPrint")
from plugins.secret import Encrypt
meta = META
e = Encrypt()
text = e.encrypt_oracle(json.dumps(meta))
decoded = json.loads(e.decrypt_oralce(text))
if decoded != meta:
    print(json.dumps({"ok": False, "error": "round-trip mismatch"}))
    raise SystemExit(1)
with open("/tmp/phase3c-config.ini", "w") as f:
    f.write(text)
    if not text.endswith("\n"):
        f.write("\n")
print(json.dumps({"ok": True, "decoded": decoded, "config_text": text}, sort_keys=True))
'''
    script = script.replace("META", json.dumps(meta, sort_keys=True))
    rc, out = run(["chroot", str(official_rootfs), "/usr/bin/python3.7", "-"],
                  input=script.encode("utf-8"))
    if rc != 0:
        raise RuntimeError("vendor config generation failed: %s" % out[-2000:])
    try:
        doc = json.loads(out.strip().splitlines()[-1])
    except Exception:
        raise RuntimeError("vendor config output unreadable: %s" % out[-2000:])
    require(doc.get("ok") is True and doc.get("decoded") == meta,
            "vendor config plugin validation failed")
    cfg = Path(official_rootfs) / "tmp/phase3c-config.ini"
    text = cfg.read_text()
    cfg.unlink()
    return text, doc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rootfs-sqsh", type=Path, required=True)
    ap.add_argument("--official-swu-dir", type=Path, required=True,
                    help="extracted official swu directory containing kernel/uboot/sw-description")
    ap.add_argument("--official-rootfs", type=Path,
                    default=Path("/root/phase2/official-1.0.6.54.20"))
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--version", default="1.0.6.54.22")
    ap.add_argument("--timestamp", default=None)
    ap.add_argument("--skip-stock-check", action="store_true")
    ap.add_argument("--no-uboot", action="store_true",
                    help="minimal-write variant: omit the awuboot image entry and "
                         "preserve the existing U-Boot; kernel/rootfs/bootenv unchanged")
    ap.add_argument("--manifest", type=Path)
    args = ap.parse_args(argv)
    rootfs = args.rootfs_sqsh.resolve()
    official = args.official_swu_dir.resolve()
    official_rootfs = args.official_rootfs.resolve()
    outdir = args.out_dir.resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    kernel = official / "kernel"
    uboot = official / "uboot"
    desc = official / "sw-description"
    require(rootfs.is_file(), "RC1 rootfs missing")
    require(official.is_dir(), "official SWU extraction missing")
    require(digest(kernel) == OFFICIAL_KERNEL_SHA, "official kernel hash mismatch")
    require(digest(uboot) == OFFICIAL_UBOOT_SHA, "official uboot hash mismatch")
    version = args.version
    desc_text = desc.read_text(encoding="utf-8")
    require(desc_text.count("1.0.6.54.20") == 3, "unexpected official sw-description version")
    desc_text = desc_text.replace("1.0.6.54.20", version)
    preserved_bootloader = bool(args.no_uboot)
    if preserved_bootloader:
        require(len(AWUBOOT_ENTRY.findall(desc_text)) == 2,
                "expected two awuboot image entries in official descriptor")
        desc_text = AWUBOOT_ENTRY.sub("", desc_text)
        require("awuboot" not in desc_text, "awuboot entry still present")
    if version.endswith(".30"):
        label, schema = "RC10", "sonicpad-phase3q-swu/1"
    elif version.endswith(".29"):
        label, schema = "RC9", "sonicpad-phase3o-swu/1"
    elif version.endswith(".28"):
        label, schema = "RC8", "sonicpad-phase3n-swu/1"
    elif version.endswith(".27"):
        label, schema = "RC7", "sonicpad-phase3i-swu/1"
    elif version.endswith(".26"):
        label, schema = "RC6", "sonicpad-phase3h-swu/1"
    elif version.endswith(".25"):
        label, schema = "RC5", "sonicpad-phase3f-swu/1"
    elif version.endswith(".24"):
        label, schema = "RC4", "sonicpad-phase3f-swu/1"
    elif version.endswith(".23"):
        label, schema = "RC3", "sonicpad-phase3e-swu/1"
    elif version.endswith(".22"):
        label, schema = "RC2", "sonicpad-phase3d-swu/1"
    else:
        label, schema = "RC1", "sonicpad-phase3c-swu/1"
    desc_text = desc_text.replace(
        "Firmware update for Tina Project",
        "SonicPad Revival %s %s (base 1.0.6.54.20)" % (
            label, "minimal-write update; no U-Boot write" if preserved_bootloader
            else "firmware update"))
    swu_name = "t800-sonic_lcd-ab_%s.swu" % version
    swu_path = outdir / swu_name
    desc_hash = hashlib.sha256(desc_text.encode("utf-8")).hexdigest()
    with tempfile.TemporaryDirectory(prefix="phase3c-swu-") as tmp:
        work = Path(tmp)
        (work / "sw-description").write_text(desc_text, encoding="utf-8")
        if not preserved_bootloader:
            shutil.copy2(uboot, work / "uboot")
        shutil.copy2(kernel, work / "kernel")
        shutil.copy2(rootfs, work / "rootfs")
        for p, mode in (("sw-description", 0o644), ("uboot", 0o755),
                        ("kernel", 0o755), ("rootfs", 0o755)):
            if (work / p).exists():
                (work / p).chmod(mode)
        md5_lines = []
        present = ["sw-description"] + ([] if preserved_bootloader else ["uboot"]) + \
                  ["kernel", "rootfs"]
        for p in present:
            md5_lines.append("%s  %s" % (digest(work / p, "md5"), p))
        (work / "cpio_item_md5").write_text("\n".join(md5_lines) + "\n",
                                            encoding="ascii")
        files = ("\n".join(present + ["cpio_item_md5"]) + "\n").encode("ascii")
        with open(swu_path, "wb") as out:
            proc = subprocess.run(["cpio", "-o", "-H", "crc", "--quiet"],
                                  cwd=str(work), input=files, stdout=out,
                                  stderr=subprocess.PIPE)
        if proc.returncode != 0:
            raise RuntimeError("cpio failed: %s" % proc.stderr.decode("utf-8", "replace"))
    timestamp = args.timestamp or time.strftime("%Y%m%d%H%M%S", time.gmtime())
    meta = {"version": int(timestamp), "hash": digest(swu_path, "md5"),
            "type": "whole_machine", "file": swu_name}
    config_text, config_check = vendor_config(official_rootfs, meta)
    cfg_path = outdir / "config.ini"
    cfg_path.write_text(config_text, encoding="utf-8")
    require(digest(swu_path, "md5") == meta["hash"], "SWU md5 changed")
    require(config_check.get("decoded") == meta, "decrypted config mismatch")
    # Validate with the stock swupdate tool in a disposable official rootfs.
    stock_result = None
    if not args.skip_stock_check:
        target = official_rootfs / "tmp/phase3c-swu-check"
        target.mkdir(parents=True, exist_ok=True)
        mounted = False
        try:
            rc, out = run(["mount", "--bind", str(outdir), str(target)])
            if rc != 0:
                raise RuntimeError("bind mount for stock swupdate check failed: " + out)
            mounted = True
            rc, out = run(["chroot", str(official_rootfs), "/sbin/swupdate",
                           "-c", "-i", "/tmp/phase3c-swu-check/" + swu_name, "-l", "5"])
            stock_result = {"rc": rc, "tail": out[-2000:]}
            require(rc == 0 and "successfully checked" in out,
                    "stock swupdate --check failed: " + out[-2000:])
        finally:
            if mounted:
                run(["umount", str(target)])
            shutil.rmtree(target, ignore_errors=True)
            for leftover in ("sw-description", "phase3c-config.ini"):
                try:
                    (official_rootfs / "tmp" / leftover).unlink()
                except FileNotFoundError:
                    pass
    manifest = {
        "schema": (schema.replace("-swu/1", "-swu-minimal/1")
                   if preserved_bootloader else schema),
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "base": ("official Creality 1.0.6.54.20 sw-description"
                 + ("" if preserved_bootloader else " + kernel/uboot")
                 + " + Revival rootfs"),
        "version": version,
        "swu": {"path": str(swu_path), "bytes": swu_path.stat().st_size,
                "sha256": digest(swu_path), "md5": digest(swu_path, "md5")},
        "config_ini": {"path": str(cfg_path), "bytes": cfg_path.stat().st_size,
                       "sha256": digest(cfg_path), "metadata": meta},
        "rootfs": {"path": str(rootfs), "bytes": rootfs.stat().st_size,
                   "sha256": digest(rootfs)},
        "kernel": {"sha256": digest(kernel), "bytes": kernel.stat().st_size},
        "uboot": ({"included": False, "preserved_existing": True,
                   "source_sha256": OFFICIAL_UBOOT_SHA,
                   "note": "omitted from SWU; existing U-Boot is not written"}
                  if preserved_bootloader else
                  {"included": True, "sha256": digest(uboot),
                   "bytes": uboot.stat().st_size}),
        "bootloader_write": not preserved_bootloader,
        "slot_effects": slot_effects(desc_text, version),
        "sw_description": {"sha256": desc_hash},
        "stock_swupdate_check": stock_result,
    }
    if args.manifest:
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                                 encoding="utf-8")
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
