#!/usr/bin/env python3
"""Reconstruct the eMMC user-area raw image from captured pieces.

Required pieces in --work-dir:
  emmc-head.img, mmcblk0p1.img ... mmcblk0p11.img, the raw UDISK image
  (default mmcblk0p12-udisk.raw.tmp), emmc-tail.img

The output is never overwritten. Geometry and source hashes are recorded in
the Phase 1 manifest; this tool only performs deterministic concatenation.
"""
import argparse
import hashlib
import os
import sys
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--p12", default="mmcblk0p12-udisk.raw.tmp")
    args = ap.parse_args()
    parts = (["emmc-head.img"] + ["mmcblk0p%d.img" % i for i in range(1, 12)]
             + [args.p12, "emmc-tail.img"])
    for p in parts:
        if not os.path.exists(os.path.join(args.work_dir, p)):
            print("missing", p, file=sys.stderr)
            return 1
    if os.path.exists(args.out):
        print("refusing to overwrite", args.out, file=sys.stderr)
        return 2
    h = hashlib.sha256()
    total = 0
    start = time.time()
    with open(args.out, "wb") as dst:
        for p in parts:
            with open(os.path.join(args.work_dir, p), "rb") as src:
                while True:
                    b = src.read(4 * 1024 * 1024)
                    if not b:
                        break
                    dst.write(b)
                    h.update(b)
                    total += len(b)
    print("bytes", total, "sha256", h.hexdigest(),
          "seconds", round(time.time() - start, 1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
