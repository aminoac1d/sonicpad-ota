#!/usr/bin/env python3
"""Reproduce the consolidated RC6 USB SWU and standalone PhoenixSuit IMG.

This reuses the complete offline RC4/RC5 build flow and adds the RC6 labels,
the online-OTA isolation policy and the standalone IMAGEWTY v3 recovery image.
No device, USB or block device is touched.
"""
from pathlib import Path
import sys

HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import phase3_build_rc4 as build  # noqa: E402


DEFAULTS = (
    ("--version", "rc6"),
    ("--swu-version", "1.0.6.54.26"),
    ("--rootfs-version", "1.0.6.54.26-rc6"),
)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if any(item in ("-h", "--help") for item in args):
        return build.main(args)
    for flag, value in DEFAULTS:
        if not any(item == flag or item.startswith(flag + "=") for item in args):
            args += [flag, value]
    if not any(item == "--ota-isolation" for item in args):
        args.append("--ota-isolation")
    if not any(item == "--validated-hotfixes" for item in args):
        args.append("--validated-hotfixes")
    if not any(item == "--recovery-template" or item.startswith("--recovery-template=")
               for item in args):
        print("phase3_build_rc6.py: --recovery-template is required for the RC6 IMG",
              file=sys.stderr)
        return 2
    return build.main(args)


if __name__ == "__main__":
    sys.exit(main())
