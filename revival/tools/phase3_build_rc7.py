#!/usr/bin/env python3
"""Reproduce the RC7 USB SWUs, rootfs and standalone PhoenixSuit IMG.

RC7 is 1.0.6.54.27-rc7.  It retains the validated Klipper v0.14/Moonraker
runtime pins, Qt bridge, virtual_sdcard reconciler, BootGuide assets and OTA
isolation policy, and adds transactional boot activation plus version-aware
persistent-overlay migration.  No device, USB or block device is touched.
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3_build_rc4 as build  # noqa: E402


DEFAULTS = (
    ("--version", "rc7"),
    ("--swu-version", "1.0.6.54.27"),
    ("--rootfs-version", "1.0.6.54.27-rc7"),
)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if any(item in ("-h", "--help") for item in args):
        return build.main(args)
    for flag, value in DEFAULTS:
        if not any(item == flag or item.startswith(flag + "=") for item in args):
            args += [flag, value]
    for flag in ("--ota-isolation", "--validated-hotfixes", "--rc7-architecture"):
        if not any(item == flag or item.startswith(flag + "=") for item in args):
            args.append(flag)
    if not any(item == "--recovery-template" or item.startswith("--recovery-template=")
               for item in args):
        print("phase3_build_rc7.py: --recovery-template is required for the RC7 IMG",
              file=sys.stderr)
        return 2
    return build.main(args)


if __name__ == "__main__":
    sys.exit(main())
