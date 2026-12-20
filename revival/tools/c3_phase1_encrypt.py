#!/usr/bin/env python3
"""Encrypt Phase 1 backup files with GPG symmetric AES-256.

The passphrase file is read from a separate location and is never copied into
the vault. Existing output files are never overwritten.
"""
import argparse
import json
import os
import subprocess
import sys


def encrypt_one(gpg, key, src, dst, compress):
    if os.path.exists(dst):
        raise RuntimeError("refusing to overwrite %s" % dst)
    cmd = [gpg, "--batch", "--no-tty", "--pinentry-mode", "loopback",
           "--passphrase-file", key, "--symmetric", "--cipher-algo", "AES256"]
    if compress:
        cmd += ["--compress-algo", "zlib", "--compress-level", "1"]
    else:
        cmd += ["--compress-algo", "none"]
    cmd += ["--output", dst, src]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if p.returncode != 0:
        raise RuntimeError("gpg failed for %s: %s" % (src, p.stdout.decode("utf-8", "replace")))
    return {"source": src, "encrypted": dst, "plain_bytes": os.path.getsize(src),
            "encrypted_bytes": os.path.getsize(dst)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpg", default="gpg")
    ap.add_argument("--key", required=True)
    ap.add_argument("--vault", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--full", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.vault, exist_ok=True)
    names = [
        ("emmc-head.img", False, "emmc-head.img.gpg"),
        ("emmc-tail.img", False, "emmc-tail.img.gpg"),
        ("mmcblk0boot0.img", False, "mmcblk0boot0.img.gpg"),
        ("mmcblk0boot1.img", False, "mmcblk0boot1.img.gpg"),
        ("UDISK-live.tar", False, "UDISK-live.tar.gpg"),
        ("overlay-live.tar", True, "overlay-live.tar.gpg"),
        ("device-metadata.tar.gz", True, "device-metadata.tar.gz.gpg"),
    ]
    for i in range(1, 12):
        names.append(("mmcblk0p%d.img" % i, False, "mmcblk0p%d.img.gpg" % i))
    names.append(("mmcblk0p12-udisk.img.gz", False, "mmcblk0p12-udisk.img.gz.gpg"))
    if args.full:
        names.append(("mmcblk0-full-reconstructed.img", True,
                      "mmcblk0-full-reconstructed.img.gpg"))
    out = []
    for src_name, compress, dst_name in names:
        src = os.path.join(args.work, src_name)
        dst = os.path.join(args.vault, "sonicpad-phase1-%s.%s" % (args.date, dst_name))
        if not os.path.exists(src):
            print("missing source", src, file=sys.stderr)
            return 2
        if os.path.exists(dst):
            print("already exists, skipping", dst, flush=True)
            out.append({"source": src, "encrypted": dst, "skipped": True})
            continue
        r = encrypt_one(args.gpg, args.key, src, dst, compress)
        print(json.dumps(r), flush=True)
        out.append(r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
