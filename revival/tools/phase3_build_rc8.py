#!/usr/bin/env python3
"""Reproduce the Phase 3N RC8 private acceptance candidate offline.

RC8 is 1.0.6.54.28-rc8.  It consolidates the validated Phase 3I/J/K/M/M.1/M.2
changes on the pinned Klipper v0.14/Moonraker runtime, BootGuide assets,
transactional boot activation, overlay migration and OTA isolation.  The
private candidate outputs stay under --work; no device, USB, block device,
network or historical RC7 artifact is modified.
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3_build_rc4 as build  # noqa: E402


DEFAULTS = (
    ("--version", "rc8"),
    ("--swu-version", "1.0.6.54.28"),
    ("--rootfs-version", "1.0.6.54.28-rc8"),
)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if any(item in ("-h", "--help") for item in args):
        return build.main(args)
    for flag, value in DEFAULTS:
        if not any(item == flag or item.startswith(flag + "=") for item in args):
            args += [flag, value]
    for flag in ("--ota-isolation", "--validated-hotfixes", "--rc8-architecture"):
        if not any(item == flag or item.startswith(flag + "=") for item in args):
            args.append(flag)
    if not any(item == "--recovery-template" or item.startswith("--recovery-template=")
               for item in args):
        print("phase3_build_rc8.py: --recovery-template is required for the RC8 IMG",
              file=sys.stderr)
        return 2
    return build.main(args)


if __name__ == "__main__":
    sys.exit(main())
