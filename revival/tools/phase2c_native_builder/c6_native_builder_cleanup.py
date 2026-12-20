#!/usr/bin/env python3
"""Ownership-checked cleanup for the Phase 2C native builder experiment."""
import argparse
import json
import os
import shutil
import sys

MAGIC = "SONICPAD_PHASE2C_NATIVE_BUILDER_OWNER"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--token", required=True)
    args = ap.parse_args()
    root = os.path.realpath(args.root)
    base = os.path.realpath("/mnt/UDISK")
    if not root.startswith(base + os.sep):
        raise SystemExit("refusing cleanup outside /mnt/UDISK")
    marker = os.path.join(root, "OWNER.json")
    if not os.path.isfile(marker):
        raise SystemExit("refusing cleanup: ownership marker missing")
    with open(marker) as f:
        m = json.load(f)
    if m.get("magic") != MAGIC or m.get("token") != args.token:
        raise SystemExit("refusing cleanup: ownership marker mismatch")
    shutil.rmtree(root)
    print("removed owned root", root)


if __name__ == "__main__":
    main()
