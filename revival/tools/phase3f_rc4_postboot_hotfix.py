#!/usr/bin/env python3
"""Approval-gated persistent runtime hotfix for the first RC4 post-boot boot.

The helper patches only files in the booted slot's writable overlay:

* all runtime-ready wait loops in klipper/moonraker/builder/proxy/health
  init scripts: 60 -> 300 seconds;
* the Moonraker config matcher in health_supervisor.py: normalize argv paths
  before comparing, so `/mnt/UDISK//printer_config/...` matches.

It never writes a block device, a SWU, slot A, the RC4 release archive or
user data.  Originals are snapshotted under /mnt/UDISK/sonicpad/hotfix/ before
any edit.  The tool is Python 3.7 compatible because it runs on the device.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import time

RUNTIME_WAIT_SECONDS = 300
INIT_TARGETS = (
    "sonicpad-builder",
    "sonicpad-routing-proxy",
    "sonicpad-health",
    "klipper_service",
    "klipper_service.2",
    "klipper_service.3",
    "klipper_service.4",
    "moonraker_service",
    "moonraker_service.2",
    "moonraker_service.3",
    "moonraker_service.4",
)
OLD_GATE = ('[ ! -f /mnt/UDISK/sonicpad/state/runtime-ready ] '
            '&& [ "$i" -lt 60 ]')
NEW_GATE = ('[ ! -f /mnt/UDISK/sonicpad/state/runtime-ready ] '
            '&& [ "$i" -lt %d ]' % RUNTIME_WAIT_SECONDS)
OLD_MATCHER = '''def moonraker_matcher(cfg):
    target = cfg.encode()

    def match(args):
        return target in args and any(b"moonraker.py" in a for a in args)
    return match
'''
NEW_MATCHER = '''def moonraker_matcher(cfg):
    target = os.path.normpath(os.fsencode(cfg))

    def match(args):
        if not any(b"moonraker.py" in a for a in args):
            return False
        return any(a and os.path.normpath(a) == target for a in args)
    return match
'''
HEALTH_REL = "usr/lib/sonicpad/health_supervisor.py"


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def patch_init_text(text, name="init script"):
    """Return (patched_text, already_patched, original_count)."""
    old = text.count(OLD_GATE)
    new = text.count(NEW_GATE)
    if old == 1 and new == 0:
        return text.replace(OLD_GATE, NEW_GATE, 1), False, old
    if old == 0 and new == 1:
        return text, True, old
    raise ValueError("%s: expected exactly one runtime-ready wait gate "
                     "(old=%d new=%d)" % (name, old, new))


def patch_health_text(text):
    """Return (patched_text, already_patched); refuse unexpected source."""
    if text.count(OLD_MATCHER) == 1 and text.count(NEW_MATCHER) == 0:
        return text.replace(OLD_MATCHER, NEW_MATCHER, 1), False
    if text.count(OLD_MATCHER) == 0 and text.count(NEW_MATCHER) == 1:
        return text, True
    raise ValueError("health_supervisor.py: unexpected moonraker_matcher block")


def targets(root):
    root = Path(root)
    out = []
    for name in INIT_TARGETS:
        out.append((root / "etc/init.d" / name, "init"))
    out.append((root / HEALTH_REL, "health"))
    return out


def planned_bytes(path, kind):
    text = path.read_text(encoding="utf-8")
    if kind == "init":
        patched, already, _ = patch_init_text(text, str(path))
    else:
        patched, already = patch_health_text(text)
    return patched, already


def live_check(root, udisk):
    root = Path(root)
    release = root / "etc/sonicpad-release"
    if not release.is_file() or "runtime=rc4" not in release.read_text("utf-8"):
        raise ValueError("refusing hotfix: target is not the RC4 release")
    current = Path(udisk) / "sonicpad/current"
    try:
        target = os.readlink(str(current))
    except OSError:
        raise ValueError("refusing hotfix: release current symlink missing")
    if target != "releases/rc4":
        raise ValueError("refusing hotfix: current release is not rc4 (%s)" % target)
    if str(root) == "/":
        cmdline = Path("/proc/cmdline").read_text("utf-8")
        if "root=/dev/mmcblk0p8" not in cmdline:
            raise ValueError("refusing hotfix: current root is not slot B p8")


def atomic_write(path, data, mode):
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=".hotfix-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, str(path))
    finally:
        try:
            if os.path.exists(tmp):
                os.unlink(tmp)
        except OSError:
            pass


def apply(root, udisk, backup_root, allow_unverified_target=False):
    if not allow_unverified_target:
        live_check(root, udisk)
    backup_root = Path(backup_root)
    backup_root.mkdir(parents=True, exist_ok=False)
    files_dir = backup_root / "files"
    records = []
    for path, kind in targets(root):
        if not path.is_file():
            raise ValueError("missing hotfix target: " + str(path))
        original = path.read_bytes()
        st = path.stat()
        text = original.decode("utf-8")
        if kind == "init":
            patched, already, _ = patch_init_text(text, str(path))
        else:
            patched, already = patch_health_text(text)
        new_bytes = patched.encode("utf-8")
        rel = str(path.relative_to(Path(root).resolve())).replace("\\", "/") \
            if str(root) not in ("/", ".") else str(path).replace("\\", "/").lstrip("/")
        record = {
            "path": rel,
            "kind": kind,
            "original_sha256": sha256_bytes(original),
            "patched_sha256": sha256_bytes(new_bytes),
            "original_mode": stat.S_IMODE(st.st_mode),
            "already_patched": already,
        }
        if not already:
            backup = files_dir / rel
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(original)
            os.chmod(str(backup), stat.S_IMODE(st.st_mode))
            if original != new_bytes:
                atomic_write(path, new_bytes, stat.S_IMODE(st.st_mode))
        record["changed"] = not already
        records.append(record)
    manifest = {
        "schema": "sonicpad-phase3f-rc4-hotfix/1",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "runtime_wait_seconds": RUNTIME_WAIT_SECONDS,
        "backup_root": str(backup_root),
        "files": records,
    }
    (backup_root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def verify(root):
    rows = []
    for path, kind in targets(root):
        if not path.is_file():
            rows.append({"path": str(path), "ok": False, "reason": "missing"})
            continue
        text = path.read_text("utf-8")
        try:
            if kind == "init":
                patched, already, _ = patch_init_text(text, str(path))
            else:
                patched, already = patch_health_text(text)
            ok = already and patched == text
            reason = None if ok else "not patched"
        except ValueError as exc:
            ok, reason = False, str(exc)
        rows.append({"path": str(path), "ok": ok, "reason": reason,
                     "sha256": sha256_file(path)})
    return {"ok": all(row["ok"] for row in rows), "files": rows}


def rollback(root, backup_root):
    manifest = json.loads((Path(backup_root) / "manifest.json").read_text("utf-8"))
    restored = []
    for rec in manifest["files"]:
        backup = Path(backup_root) / "files" / rec["path"]
        target = Path(root) / rec["path"]
        if not backup.is_file():
            continue
        if target.is_file() and sha256_file(target) == rec["original_sha256"]:
            restored.append({"path": rec["path"], "already_original": True})
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(target, backup.read_bytes(), rec.get("original_mode", 0o644))
        restored.append({"path": rec["path"],
                         "sha256": sha256_file(target),
                         "already_original": False})
    return {"ok": True, "restored": restored}


def status(root):
    result = verify(root)
    result["patched_count"] = sum(1 for row in result["files"] if row["ok"])
    result["total"] = len(result["files"])
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("apply", "verify", "status", "rollback"))
    ap.add_argument("--root", default="/")
    ap.add_argument("--udisk", default="/mnt/UDISK")
    ap.add_argument("--backup-root", default=None)
    ap.add_argument("--allow-unverified-target", action="store_true",
                    help="test-only: skip RC4/slot-B release checks")
    args = ap.parse_args(argv)
    root = args.root
    if args.action == "apply":
        backup_root = args.backup_root
        if not backup_root:
            backup_root = os.path.join(
                args.udisk, "sonicpad/hotfix",
                "rc4-postboot-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
        result = apply(root, args.udisk, backup_root,
                       args.allow_unverified_target)
        result["verified_after_apply"] = verify(root)
    elif args.action == "verify" or args.action == "status":
        result = verify(root) if args.action == "verify" else status(root)
    else:
        if not args.backup_root:
            ap.error("--backup-root is required for rollback")
        result = rollback(root, args.backup_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
