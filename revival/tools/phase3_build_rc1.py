#!/usr/bin/env python3
"""Reproduce the Phase 3C RC1 release, rootfs and offline SWU candidate.

All expensive outputs stay under --work. The script never touches a device,
USB, block device or the private C3 archive. It expects the private C3 runtime
archive, the pinned builder tree and the official 1.0.6.54.20 extraction.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import phase3_release as rel
import phase3_rootfs
import phase3_swu


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runtime", type=Path, required=True)
    ap.add_argument("--builder", type=Path, default=HERE.parent / "mcu_builder")
    ap.add_argument("--official-rootfs", type=Path, required=True)
    ap.add_argument("--official-swu-dir", type=Path, required=True,
                    help="extracted official swu directory containing kernel/uboot/sw-description")
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--version", default="rc2")
    ap.add_argument("--swu-version", default="1.0.6.54.22")
    ap.add_argument("--rootfs-version", default="1.0.6.54.22-rc2")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    work = args.work.resolve()
    if work.exists():
        if not args.force:
            ap.error("work directory exists; use --force to replace")
        shutil.rmtree(work)
    work.mkdir(parents=True)
    lab = work / "lab"
    release_dir = work / "release-%s" % args.version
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
    ])
    swu_dir = work / ("swu-%s" % args.version)
    swu_manifest = work / ("swu-%s-manifest.json" % args.version)
    phase3_swu.main([
        "--rootfs-sqsh", str(rootfs_image),
        "--official-swu-dir", str(args.official_swu_dir),
        "--official-rootfs", str(args.official_rootfs),
        "--out-dir", str(swu_dir),
        "--version", args.swu_version,
        "--manifest", str(swu_manifest),
    ])
    print(json.dumps({
        "released": packed,
        "rootfs_manifest": str(rootfs_manifest),
        "swu_manifest": str(swu_manifest),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
