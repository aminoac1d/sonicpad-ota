#!/usr/bin/env python3
"""Offline MCU firmware build prototype for the SonicPad original UI contract.

The script builds a Klipper MCU image inside a *disposable* arm64 vendor
rootfs using the vendor cross toolchain. It consumes the same Klipper .config
payload that the original Qt/frontend workflow sends to the local compile
endpoint, and emits the same kind of firmware artifact (klipper.bin/elf).

It does not contact the network, a printer, or a SonicPad device. The supplied
build root is modified (source tree, .config, out/) and must be disposable.
"""
import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, log, cwd=None):
    log.write("+ %r\n" % (cmd,))
    log.flush()
    p = subprocess.run(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                       text=True)
    return p.returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-root", required=True,
                    help="disposable arm64 vendor rootfs; source at /usr/share/klipper")
    ap.add_argument("--config", required=True, help="Klipper .config payload")
    ap.add_argument("--out-dir", required=True, help="new host output directory")
    ap.add_argument("--version", default=None,
                    help="optional value for klippy/.version; source commit/release")
    ap.add_argument("--jobs", type=int, default=6)
    args = ap.parse_args()
    br = os.path.abspath(args.build_root)
    if not os.path.isdir(os.path.join(br, "usr", "share", "klipper")):
        print("build root lacks /usr/share/klipper", file=sys.stderr)
        return 2
    if os.path.exists(args.out_dir) and os.listdir(args.out_dir):
        print("refusing to overwrite non-empty output dir", file=sys.stderr)
        return 2
    os.makedirs(args.out_dir, exist_ok=True)
    source = os.path.join(br, "usr", "share", "klipper")
    # Klipper v0.13/v0.14 use CPP=cpp; the vendor rootfs has no cpp.
    cpp = os.path.join(br, "usr", "share", "gcc-arm-none-eabi", "bin", "cpp")
    if not os.path.exists(cpp):
        os.symlink("arm-none-eabi-cpp", cpp)
    if not os.path.exists(os.path.join(br, "dev", "null")):
        os.mknod(os.path.join(br, "dev", "null"), 0o666, os.makedev(1, 3))
    shutil.copy2(args.config, os.path.join(source, ".config"))
    if args.version:
        open(os.path.join(source, "klippy", ".version"), "w").write(args.version + "\n")
    log_path = os.path.join(args.out_dir, "build.log")
    t0 = time.time()
    with open(log_path, "w") as log:
        rc_old = run(["chroot", br, "/bin/sh", "-c",
                      "export PATH=/usr/share/gcc-arm-none-eabi/bin:/usr/share/avr-gcc/bin:/usr/bin:/bin; "
                      "cd /usr/share/klipper; make olddefconfig"], log)
        rc_clean = run(["chroot", br, "/bin/sh", "-c",
                        "export PATH=/usr/share/gcc-arm-none-eabi/bin:/usr/share/avr-gcc/bin:/usr/bin:/bin; "
                        "cd /usr/share/klipper; make clean"], log)
        rc_build = run(["chroot", br, "/bin/sh", "-c",
                        "export PATH=/usr/share/gcc-arm-none-eabi/bin:/usr/share/avr-gcc/bin:/usr/bin:/bin; "
                        "cd /usr/share/klipper; make -j%d" % args.jobs], log)
    status = "ok" if rc_old == 0 and rc_clean == 0 and rc_build == 0 else "failed"
    result = {
        "status": status,
        "rc_olddefconfig": rc_old,
        "rc_clean": rc_clean,
        "rc_build": rc_build,
        "build_seconds": round(time.time() - t0, 2),
        "config_sha256": sha256(args.config),
        "version_requested": args.version,
        "build_root": br,
        "hostname": socket.gethostname(),
        "outputs": {},
    }
    for name in ("klipper.bin", "klipper.elf"):
        src = os.path.join(source, "out", name)
        if os.path.exists(src):
            dst = os.path.join(args.out_dir, name)
            shutil.copy2(src, dst)
            result["outputs"][name] = {"bytes": os.path.getsize(dst),
                                       "sha256": sha256(dst)}
    with open(os.path.join(args.out_dir, "manifest.json"), "w") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result), flush=True)
    return 0 if status == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
