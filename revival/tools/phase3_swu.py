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

OFFICIAL_KERNEL_SHA = "f2c44754c5ebe646f490d2084596ad8ce757bedaa8e83b33735e809fd91f54f9"
OFFICIAL_UBOOT_SHA = "75cafea0a6ad175bbda7cf9521634460adc5a3dee107f91dfba4e780f6fa4b8e"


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
    label = "RC2" if version.endswith(".22") else "RC1"
    desc_text = desc_text.replace("Firmware update for Tina Project",
                                  "SonicPad Revival %s firmware update (base 1.0.6.54.20)" % label)
    swu_name = "t800-sonic_lcd-ab_%s.swu" % version
    swu_path = outdir / swu_name
    desc_hash = hashlib.sha256(desc_text.encode("utf-8")).hexdigest()
    with tempfile.TemporaryDirectory(prefix="phase3c-swu-") as tmp:
        work = Path(tmp)
        (work / "sw-description").write_text(desc_text, encoding="utf-8")
        shutil.copy2(uboot, work / "uboot")
        shutil.copy2(kernel, work / "kernel")
        shutil.copy2(rootfs, work / "rootfs")
        for p, mode in (("sw-description", 0o644), ("uboot", 0o755),
                        ("kernel", 0o755), ("rootfs", 0o755)):
            (work / p).chmod(mode)
        md5_lines = []
        for p in ("sw-description", "uboot", "kernel", "rootfs"):
            md5_lines.append("%s  %s" % (digest(work / p, "md5"), p))
        (work / "cpio_item_md5").write_text("\n".join(md5_lines) + "\n",
                                            encoding="ascii")
        files = b"sw-description\nuboot\nkernel\nrootfs\ncpio_item_md5\n"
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
        "schema": "sonicpad-phase3d-swu/1",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "base": "official Creality 1.0.6.54.20 kernel/uboot/sw-description + RC1 rootfs",
        "version": version,
        "swu": {"path": str(swu_path), "bytes": swu_path.stat().st_size,
                "sha256": digest(swu_path), "md5": digest(swu_path, "md5")},
        "config_ini": {"path": str(cfg_path), "bytes": cfg_path.stat().st_size,
                       "sha256": digest(cfg_path), "metadata": meta},
        "rootfs": {"path": str(rootfs), "bytes": rootfs.stat().st_size,
                   "sha256": digest(rootfs)},
        "kernel": {"sha256": digest(kernel), "bytes": kernel.stat().st_size},
        "uboot": {"sha256": digest(uboot), "bytes": uboot.stat().st_size},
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
