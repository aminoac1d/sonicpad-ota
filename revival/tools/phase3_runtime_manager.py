#!/usr/bin/env python3
"""Production runtime release manager for the SonicPad RC1 rootfs.

Runs with the stock Python 3.7 interpreter so release selection does not depend
on the modern runtime it is selecting. Release archives contain one top-level
version directory with a verified .phase3.json manifest. The manager never
touches printer configs, calibration data, stock services or the OS.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import urllib.request

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import phase3_release as rel


def device_root(value):
    root = Path(value)
    if root.is_symlink():
        raise ValueError("linked release root")
    root = root.resolve()
    if str(root) != "/mnt/UDISK/sonicpad" and not str(root).startswith("/mnt/UDISK/sonicpad/"):
        raise ValueError("unexpected device release root")
    return root


def validate_current(root):
    try:
        return rel.link_value(root, "current")
    except Exception:
        return None


def seed(root, archive, version, expected_sha256=None):
    root = device_root(root)
    rel.recover(root, allow_device=True)
    archive = Path(archive)
    if expected_sha256 and rel.lc.sha256_file(archive) != expected_sha256:
        raise ValueError("seed archive checksum mismatch")
    need_install = False
    with rel.locked(root, allow_device=True) as lab:
        dest = lab / "releases" / version
        if not dest.is_dir() or not (dest / ".phase3.json").is_file():
            need_install = True
        else:
            try:
                rel.verify(lab, version)
            except Exception:
                broken = lab / "releases" / (
                    version + ".corrupt." + str(int(rel.time.time())))
                os.rename(dest, broken)
                need_install = True
    if need_install:
        rel.install_archive(root, archive, expected_sha256=expected_sha256,
                            version=version, allow_device=True)
    rel.verify(root, version)
    with rel.locked(root, allow_device=True) as lab:
        current = validate_current(lab)
        if current is None:
            # Preserve a valid previous pointer if the current pointer is broken.
            try:
                previous = rel.link_value(lab, "previous")
            except Exception:
                previous = None
            rel.write_json(lab / ".phase3-pending",
                           {"current": current, "previous": previous})
            rel.point(lab, "current", version)
            (lab / ".phase3-pending").unlink()
            rel.sync_dir(lab)
    return root


def printer_busy():
    """Best-effort guard: return True only when Moonraker reports a print."""
    try:
        with urllib.request.urlopen(
                "http://127.0.0.1:7125/printer/objects/query?print_stats",
                timeout=2) as r:
            doc = json.loads(r.read(131072).decode("utf-8"))
        state = (doc.get("result") or {}).get("status", {}).get(
            "print_stats", {}).get("state")
        return state in ("printing", "paused")
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("seed")
    p.add_argument("--root", required=True)
    p.add_argument("--archive", required=True)
    p.add_argument("--version", default="rc1")
    p.add_argument("--sha256")

    p = sub.add_parser("install")
    p.add_argument("--root", required=True)
    p.add_argument("--archive", required=True)
    p.add_argument("--sha256")
    p.add_argument("--version")

    for name in ("verify", "activate", "commit", "rollback", "status", "recover"):
        p = sub.add_parser(name)
        p.add_argument("--root", required=True)
        if name in ("verify", "activate"):
            p.add_argument("--version", required=True)
        if name == "activate":
            p.add_argument("--force", action="store_true")
        if name == "rollback":
            p.add_argument("--version", help="ignored; kept for script clarity")

    args = ap.parse_args(argv)
    try:
        root = device_root(args.root)
        if args.command == "seed":
            seed(root, args.archive, args.version, args.sha256)
            print(json.dumps({"ok": True, "root": str(root),
                              "result": rel.status(root, allow_device=True)}, sort_keys=True))
        elif args.command == "install":
            path = rel.install_archive(root, args.archive, args.sha256, args.version,
                                       allow_device=True)
            print(json.dumps({"ok": True, "installed": str(path)}, sort_keys=True))
        elif args.command == "verify":
            path = rel.verify(root, args.version)
            print(json.dumps({"ok": True, "release": str(path)}, sort_keys=True))
        elif args.command == "activate":
            busy = printer_busy()
            if busy and not args.force:
                raise ValueError("printer is printing/paused; use --force only when safe")
            rel.activate_release(root, args.version, allow_device=True)
            print(json.dumps({"ok": True, "printer_busy": busy,
                              "result": rel.status(root, allow_device=True)},
                             sort_keys=True))
        elif args.command == "commit":
            rel.commit_trial(root, allow_device=True)
            print(json.dumps({"ok": True, "result": rel.status(root, allow_device=True)},
                             sort_keys=True))
        elif args.command == "rollback":
            restored = rel.rollback(root, allow_device=True)
            print(json.dumps({"ok": True, "restored": restored,
                              "result": rel.status(root, allow_device=True)}, sort_keys=True))
        elif args.command == "recover":
            restored = rel.recover(root, allow_device=True)
            print(json.dumps({"ok": True, "restored": restored,
                              "result": rel.status(root, allow_device=True)}, sort_keys=True))
        elif args.command == "status":
            print(json.dumps({"ok": True, "result": rel.status(root, allow_device=True)},
                             sort_keys=True))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)},
                         sort_keys=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
