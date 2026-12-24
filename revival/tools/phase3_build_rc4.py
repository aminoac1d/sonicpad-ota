#!/usr/bin/env python3
"""Reproduce the Phase 3F RC4 release, rootfs and offline SWU candidates.

Adds the generated v0.14 BootGuide asset stage to the RC3 build flow.  The
legacy stock MCU firmware is quarantined first, then the verified generated
assets/manifest are installed at the stock paths.  All private outputs stay
under --work; RC1/RC2/RC3 work roots are untouched unless explicitly selected.
No device, USB or block device is used.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import phase3_release as rel  # noqa: E402
import phase3_rootfs  # noqa: E402
import phase3_swu  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runtime", type=Path, required=True)
    ap.add_argument("--builder", type=Path, default=HERE.parent / "mcu_builder")
    ap.add_argument("--official-rootfs", type=Path, required=True)
    ap.add_argument("--official-swu-dir", type=Path, required=True,
                    help="extracted official swu directory containing kernel/uboot/sw-description")
    ap.add_argument("--bootguide-assets", type=Path, required=True,
                    help="stage directory produced by phase3f_bootguide_pipeline.py")
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--version", default="rc4")
    ap.add_argument("--swu-version", default="1.0.6.54.24")
    ap.add_argument("--rootfs-version", default="1.0.6.54.24-rc4")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--full-swu-only", action="store_true",
                    help="skip the minimal-write candidate")
    args = ap.parse_args(argv)
    work = args.work.resolve()
    if work.exists():
        if not args.force:
            ap.error("work directory exists; use --force to replace")
        shutil.rmtree(work)
    work.mkdir(parents=True)
    lab = work / "lab"
    release_dir = work / ("release-%s" % args.version)
    release_archive = release_dir / ("release-%s.tar.gz" % args.version)
    release_dir.mkdir(parents=True)
    rel.stage(lab, args.version, args.runtime, args.builder, rel.pins())
    packed = rel.pack_release(lab, args.version, release_archive)
    rootfs_tree = work / ("rootfs-%s" % args.version)
    rootfs_image = work / ("rootfs-%s.sqsh" % args.version)
    rootfs_manifest = work / ("rootfs-%s-manifest.json" % args.version)
    phase3_rootfs.main([
        "--official-rootfs", str(args.official_rootfs),
        "--release-archive", str(release_archive),
        "--release-version", args.version,
        "--rootfs-version", args.rootfs_version,
        "--tree", str(rootfs_tree),
        "--squashfs", str(rootfs_image),
        "--manifest", str(rootfs_manifest),
        "--bootguide-assets", str(args.bootguide_assets.resolve()),
    ])
    swus = {}
    variants = [("full", False)]
    if not args.full_swu_only:
        variants.append(("minimal", True))
    for label, no_uboot in variants:
        directory = work / (("swu-%s" if label == "full" else "swu-%s-minimal") % args.version)
        manifest = work / (("swu-%s-manifest.json" if label == "full" else
                            "swu-%s-minimal-manifest.json") % args.version)
        phase3_swu.main([
            "--rootfs-sqsh", str(rootfs_image),
            "--official-swu-dir", str(args.official_swu_dir),
            "--official-rootfs", str(args.official_rootfs),
            "--out-dir", str(directory),
            "--version", args.swu_version,
            "--manifest", str(manifest),
        ] + (["--no-uboot"] if no_uboot else []))
        swus[label] = {"dir": str(directory), "manifest": str(manifest)}
    print(json.dumps({
        "released": packed,
        "rootfs_manifest": str(rootfs_manifest),
        "swus": swus,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
