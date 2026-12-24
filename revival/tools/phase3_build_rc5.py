#!/usr/bin/env python3
"""Reproduce the RC5 release candidate with the RC4 post-boot hotfixes.

This is the same offline build pipeline as `phase3_build_rc4.py`, with the
next-release version labels defaulted to rc5 / 1.0.6.54.25.  The complete
RC4 BootGuide asset restoration and quarantine stage is retained.
"""
from pathlib import Path
import sys

HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import phase3_build_rc4 as build  # noqa: E402


DEFAULTS = (
    ("--version", "rc5"),
    ("--swu-version", "1.0.6.54.25"),
    ("--rootfs-version", "1.0.6.54.25-rc5"),
)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    for flag, value in DEFAULTS:
        if not any(item == flag or item.startswith(flag + "=") for item in args):
            args += [flag, value]
    return build.main(args)


if __name__ == "__main__":
    sys.exit(main())
