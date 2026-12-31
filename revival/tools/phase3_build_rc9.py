#!/usr/bin/env python3
"""Reproduce the Phase 3O RC9 consolidated private candidate offline.

RC9 is 1.0.6.54.29-rc9.  It folds the proven Phase 3I/J/K/M/M.1/M.2 and
Phase 3N-C corrections into one rootfs/runtime seed so a normal USB update or
clean PC recovery does not require SSH hotfixes.  Private outputs stay under
--work; no device, USB, block device, network or historical artifact is
modified.
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3_build_rc4 as build  # noqa: E402


DEFAULTS = (
    ("--version", "rc9"),
    ("--swu-version", "1.0.6.54.29"),
    ("--rootfs-version", "1.0.6.54.29-rc9"),
)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if any(item in ("-h", "--help") for item in args):
        return build.main(args)
    for flag, value in DEFAULTS:
        if not any(item == flag or item.startswith(flag + "=") for item in args):
            args += [flag, value]
    for flag in ("--ota-isolation", "--validated-hotfixes", "--rc9-architecture"):
        if not any(item == flag or item.startswith(flag + "=") for item in args):
            args.append(flag)
    if not any(item == "--recovery-template" or item.startswith("--recovery-template=")
               for item in args):
        print("phase3_build_rc9.py: --recovery-template is required for the RC9 IMG",
              file=sys.stderr)
        return 2
    return build.main(args)


if __name__ == "__main__":
    sys.exit(main())
