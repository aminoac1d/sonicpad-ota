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
import printer_state as ps
import service_control as sc


def device_root(value):
    root = Path(value)
    if root.is_symlink():
        raise ValueError("linked release root")
    root = root.resolve()
    if str(root) != "/mnt/UDISK/sonicpad" and not str(root).startswith("/mnt/UDISK/sonicpad/"):
        raise ValueError("unexpected device release root")
    return root


def validate_current(root, verified=()):
    try:
        name = rel.raw_link_value(root, "current")
        if name is not None and name not in verified:
            rel.verify(root, name)
        return name
    except Exception:
        return None


def status_after(root):
    """Report pointers after an operation that already verified the releases."""
    return rel.status(root, allow_device=True, verify_targets=False)


def seed(root, archive, version, expected_sha256=None):
    root = device_root(root)
    rel.recover(root, allow_device=True)
    archive = Path(archive)
    if expected_sha256 and rel.lc.sha256_file(archive) != expected_sha256:
        raise ValueError("seed archive checksum mismatch")
    need_install = False
    verified = set()
    with rel.locked(root, allow_device=True) as lab:
        dest = lab / "releases" / version
        if not dest.is_dir() or not (dest / ".phase3.json").is_file():
            need_install = True
        else:
            try:
                rel.verify(lab, version)
                verified.add(version)
            except Exception:
                broken = lab / "releases" / (
                    version + ".corrupt." + str(int(rel.time.time())))
                os.rename(dest, broken)
                need_install = True
    if need_install:
        rel.install_archive(root, archive, expected_sha256=expected_sha256,
                            version=version, allow_device=True)
        verified.add(version)
    with rel.locked(root, allow_device=True) as lab:
        current = validate_current(lab, verified)
        if current is None:
            # Preserve a valid previous pointer if the current pointer is broken.
            try:
                previous = rel.raw_link_value(lab, "previous")
                if previous is not None and previous not in verified:
                    rel.verify(lab, previous)
            except Exception:
                previous = None
            rel.write_json(lab / ".phase3-pending",
                           {"current": current, "previous": previous})
            rel.point(lab, "current", version, checked=version in verified)
            stale = lab / ".phase3-trial"
            if stale.is_file():
                try:
                    os.replace(str(stale), str(lab / (
                        ".phase3-trial.seed-stale." + str(int(rel.time.time())))))
                except OSError:
                    pass
            (lab / ".phase3-pending").unlink()
            rel.sync_dir(lab)
    return root


def boot_activate(root, version, require_device_path=True):
    """Select this rootfs's seed before services start; never restart here.

    The existing anchored trial journal remains the transaction: services
    start from the candidate, the vendor-Python health supervisor commits
    after consecutive healthy samples, or restores the old pointers and
    records the candidate as rejected.  A rejected manifest is not retried on
    every boot; an explicit ``activate`` (or a different manifest) retries it.
    """
    if require_device_path:
        root = device_root(root)
    else:
        root = Path(root).resolve()
    rel.recover(root, allow_device=require_device_path)
    # A trial left behind by a different boot means the candidate never
    # completed its health window (power loss/abrupt reboot).  It must not
    # block the selected seed forever, and it must not be silently committed.
    stale_trial = root / ".phase3-trial"
    if stale_trial.is_file() and not stale_trial.is_symlink():
        try:
            trial_doc = json.loads(stale_trial.read_text(encoding="utf-8"))
        except Exception:
            trial_doc = None
        trial_boot = (trial_doc or {}).get("boot_id")
        if trial_boot and trial_boot != rel.boot_id():
            rel.rollback_trial(root, allow_device=require_device_path)
    path = rel.verify(root, version)
    anchor = rel.manifest_sha256(path)
    current = rel.raw_link_value(root, "current")
    if current == version:
        return {
            "ok": True,
            "action": "already-active",
            "active": version,
            "previous": rel.raw_link_value(root, "previous"),
            "trial": (root / ".phase3-trial").is_file(),
            "manifest_sha256": anchor,
        }
    rejected = rel.rejected_activation(root) or {}
    if (rejected.get("release") == version and
            rejected.get("manifest_sha256") == anchor):
        rel.require(current is not None, "rejected candidate has no fallback release")
        rel.verify(root, current)
        return {
            "ok": True,
            "action": "stayed-on-rejected-fallback",
            "active": current,
            "requested": version,
            "rejected_reason": rejected.get("reason"),
            "rejected_utc": rejected.get("rejected_utc"),
            "manifest_sha256": anchor,
        }
    if os.path.lexists(root / ".phase3-trial"):
        trial = json.loads((root / ".phase3-trial").read_text())
        raise ValueError("another runtime trial is pending: %s" %
                         trial.get("current"))
    if os.path.lexists(root / ".phase3-pending"):
        raise ValueError("unresolved release journal remains after recovery")
    rel.activate_release(root, version, allow_device=require_device_path)
    return {
        "ok": True,
        "action": "activated-trial",
        "active": version,
        "previous": current,
        "trial": True,
        "manifest_sha256": anchor,
        "root": str(root),
    }


def printer_safety():
    """Inspect all four configured/enabled printer instances."""
    return ps.inspect_all()


def safety_error(state, force=False):
    if state.get("busy_slots"):
        return "printing/paused on slots %r; operation refused" % state["busy_slots"]
    if state.get("unknown_slots") and not force:
        return "unknown printer state on slots %r; use --force only for an intentional override" % state["unknown_slots"]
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

    p = sub.add_parser("boot-activate")
    p.add_argument("--root", required=True)
    p.add_argument("--version", required=True)

    for name in ("verify", "activate", "commit", "rollback", "status", "recover"):
        p = sub.add_parser(name)
        p.add_argument("--root", required=True)
        if name in ("verify", "activate"):
            p.add_argument("--version", required=True)
        if name == "activate":
            p.add_argument("--force", action="store_true")
        if name == "rollback":
            p.add_argument("--version", help="ignored; kept for script clarity")
            p.add_argument("--force", action="store_true")
        if name == "recover":
            p.add_argument("--no-restart", action="store_true")
            p.add_argument("--force", action="store_true")

    args = ap.parse_args(argv)
    try:
        root = device_root(args.root)
        if args.command == "seed":
            seed(root, args.archive, args.version, args.sha256)
            print(json.dumps({"ok": True, "root": str(root),
                              "result": status_after(root)}, sort_keys=True))
        elif args.command == "install":
            path = rel.install_archive(root, args.archive, args.sha256, args.version,
                                       allow_device=True)
            print(json.dumps({"ok": True, "installed": str(path)}, sort_keys=True))
        elif args.command == "boot-activate":
            result = boot_activate(root, args.version)
            print(json.dumps(result, sort_keys=True))
        elif args.command == "verify":
            path = rel.verify(root, args.version)
            print(json.dumps({"ok": True, "release": str(path)}, sort_keys=True))
        elif args.command == "activate":
            with sc.operation_lock(root):
                safety = printer_safety()
                err = safety_error(safety, args.force)
                if err:
                    raise ValueError(err)
                rel.activate_release(root, args.version, allow_device=True)
                code, restart = sc.restart(root, allow_unknown=args.force,
                                           force=args.force)
                rollback = None
                if code == 1:
                    try:
                        rel.rollback_trial(root, allow_device=True)
                        code2, restart2 = sc.restart(root, allow_unknown=True,
                                                     force=True)
                        rollback = {"restart_code": code2, "restart": restart2}
                    except Exception as e:
                        rollback = {"error": "%s: %s" % (type(e).__name__, e)}
                print(json.dumps({
                    "ok": code == 0,
                    "printer_safety": safety,
                    "restart_code": code,
                    "restart": restart,
                    "rollback_after_failed_restart": rollback,
                    "result": status_after(root),
                }, sort_keys=True))
                if code != 0:
                    return 1
        elif args.command == "commit":
            rel.commit_trial(root, allow_device=True)
            print(json.dumps({"ok": True, "result": status_after(root)},
                             sort_keys=True))
        elif args.command == "rollback":
            with sc.operation_lock(root):
                safety = printer_safety()
                err = safety_error(safety, args.force)
                if err:
                    raise ValueError(err)
                restored = rel.rollback(root, allow_device=True)
                code, restart = sc.restart(root, allow_unknown=args.force,
                                           force=args.force)
                print(json.dumps({
                    "ok": code == 0,
                    "restored": restored,
                    "printer_safety": safety,
                    "restart_code": code,
                    "restart": restart,
                    "result": status_after(root),
                }, sort_keys=True))
                if code != 0:
                    return 1
        elif args.command == "recover":
            with sc.operation_lock(root):
                restored = rel.recover(root, allow_device=True)
                if args.no_restart:
                    print(json.dumps({"ok": True, "restored": restored,
                                      "result": status_after(root)},
                                     sort_keys=True))
                else:
                    safety = printer_safety()
                    err = safety_error(safety, args.force)
                    if err:
                        print(json.dumps({
                            "ok": False,
                            "restored": restored,
                            "error": err,
                            "printer_safety": safety,
                            "result": status_after(root),
                        }, sort_keys=True))
                        return 1
                    code, restart = sc.restart(root, allow_unknown=args.force,
                                               force=args.force)
                    print(json.dumps({
                        "ok": code == 0,
                        "restored": restored,
                        "restart_code": code,
                        "restart": restart,
                        "printer_safety": safety,
                        "result": status_after(root),
                    }, sort_keys=True))
                    if code != 0:
                        return 1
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
