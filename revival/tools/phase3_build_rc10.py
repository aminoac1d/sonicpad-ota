#!/usr/bin/env python3
"""Reproduce the Phase 3Q RC10 corrective candidate offline.

RC10 is 1.0.6.54.30-rc10.  It carries the Phase 3P/3Q boot-lifecycle,
truthful-identity, upload-print, extruder-settings and M25 pause/resume
corrections plus the supported RC10 package compatibility.  Private outputs
stay under --work; no device, USB, block device, network, cloud or historical
artifact is modified.
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3_build_rc4 as build  # noqa: E402


DEFAULTS = (
    ("--version", "rc10"),
    ("--swu-version", "1.0.6.54.30"),
    ("--rootfs-version", "1.0.6.54.30-rc10"),
)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if any(item in ("-h", "--help") for item in args):
        return build.main(args)
    for flag, value in DEFAULTS:
        if not any(item == flag or item.startswith(flag + "=") for item in args):
            args += [flag, value]
    for flag in ("--ota-isolation", "--validated-hotfixes", "--rc10-architecture"):
        if not any(item == flag or item.startswith(flag + "=") for item in args):
            args.append(flag)
    if not any(item == "--recovery-template" or item.startswith("--recovery-template=")
               for item in args):
        print("phase3_build_rc10.py: --recovery-template is required for the RC10 IMG",
              file=sys.stderr)
        return 2
    return build.main(args)


if __name__ == "__main__":
    sys.exit(main())
