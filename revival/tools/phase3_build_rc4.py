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
import phase3h_phoenix_img  # noqa: E402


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
    ap.add_argument("--ota-isolation", action="store_true",
                    help="enable RC6 online-OTA isolation in the rootfs")
    ap.add_argument("--validated-hotfixes", action="store_true",
                    help="embed the validated RC4/RC5 Qt bridge and virtual_sdcard hotfixes")
    ap.add_argument("--rc7-architecture", "--rc8-architecture", "--rc9-architecture",
                    "--rc10-architecture",
                    dest="rc7_architecture", action="store_true",
                    help="install transactional activation and version-aware overlay migration")
    ap.add_argument("--recovery-template", type=Path,
                    help="official Allwinner IMAGEWTY v3 template for a standalone PhoenixSuit IMG")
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
    rootfs_args = [
        "--official-rootfs", str(args.official_rootfs),
        "--release-archive", str(release_archive),
        "--release-version", args.version,
        "--rootfs-version", args.rootfs_version,
        "--tree", str(rootfs_tree),
        "--squashfs", str(rootfs_image),
        "--manifest", str(rootfs_manifest),
        "--bootguide-assets", str(args.bootguide_assets.resolve()),
    ]
    if args.ota_isolation:
        rootfs_args.append("--ota-isolation")
    if args.validated_hotfixes:
        rootfs_args.append("--validated-hotfixes")
    if args.rc7_architecture:
        rootfs_args.append("--rc8-architecture" if args.version == "rc8"
                           else ("--rc9-architecture" if args.version == "rc9"
                                 else ("--rc10-architecture" if args.version == "rc10"
                                       else "--rc7-architecture")))
    phase3_rootfs.main(rootfs_args)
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
    img_result = None
    if args.recovery_template:
        official_dir = args.official_swu_dir.resolve()
        img_dir = work / ("img-%s" % args.version)
        img_dir.mkdir(parents=True)
        img_path = img_dir / ("t800-sonic_lcd_uart0-%s.img" % args.swu_version)
        img_manifest = work / ("img-%s-manifest.json" % args.version)
        img_doc = phase3h_phoenix_img.build_image(
            args.recovery_template,
            official_dir / "kernel",
            official_dir / "uboot",
            rootfs_image,
            img_path,
            args.swu_version,
            manifest_path=img_manifest,
            enforce_pins=True,
        )
        img_result = {
            "dir": str(img_dir),
            "path": str(img_path),
            "manifest": str(img_manifest),
            "bytes": img_doc["image"]["bytes"],
            "sha256": img_doc["image"]["sha256"],
        }
    print(json.dumps({
        "released": packed,
        "rootfs_manifest": str(rootfs_manifest),
        "swus": swus,
        "ota_isolation": bool(args.ota_isolation),
        "img": img_result,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
