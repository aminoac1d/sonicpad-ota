#!/usr/bin/env python3
"""Install the persistent all-slot virtual_sdcard reconciler boot hook.

This is an overlay-only, reversible companion to ``phase3g_virtual_sdcard_fix.py``.
It installs the reconciler under /usr/lib/sonicpad and adds one idempotent
call to the existing runtime_boot.sh (which runs before Klipper/Moonraker).
No release-tree, slot-A, printer-MCU or G-code files are touched.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time

FIX_REL = "usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py"
RUNTIME_BOOT_REL = "usr/lib/sonicpad/runtime_boot.sh"
HOOK_START = "# phase3g-virtual-sdcard-reconcile:start"
HOOK_END = "# phase3g-virtual-sdcard-reconcile:end"
HOOK_BLOCK = (
    HOOK_START + "\n"
    "# Keep all four slots' virtual_sdcard path aligned with the Creality upload root.\n"
    'if [ -x "$PY" ] && [ -f /usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py ]; then\n'
    '    "$PY" /usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py apply --root / --udisk /mnt/UDISK --quiet >/dev/null 2>&1 || log "WARNING: virtual_sdcard path reconcile failed"\n'
    "fi\n"
    + HOOK_END + "\n"
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _target(root, rel):
    return Path(root) / rel.lstrip("/")


def patch_runtime_boot(text):
    if HOOK_START in text or HOOK_END in text:
        if HOOK_BLOCK in text:
            return text, False
        raise ValueError("runtime_boot.sh contains a partial virtual_sdcard hook")
    marker = '\nSEED=""\n'
    if text.count(marker) != 1:
        raise ValueError("runtime_boot.sh SEED anchor not found exactly once")
    return text.replace(marker, "\n" + HOOK_BLOCK + marker, 1), True


def _atomic_write(path, data, mode):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".vd-hook-", dir=str(path.parent))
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


def apply(root, fix_source, backup_root=None, allow_unverified_target=False):
    root = str(root)
    rel_release = _target(root, "etc/sonicpad-release")
    if not allow_unverified_target:
        if not rel_release.is_file() or "runtime=rc4" not in rel_release.read_text("utf-8"):
            raise ValueError("refusing virtual_sdcard hotfix: target is not RC4 runtime")
    if backup_root is None:
        backup_root = str(_target(root, "mnt/UDISK/sonicpad/hotfix") /
                          ("virtual-sdcard-hook-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())))
    backup_root = Path(backup_root)
    backup_root.mkdir(parents=True, exist_ok=False)
    rows = []
    changed = []
    # 1. runtime_boot.sh
    boot_path = _target(root, RUNTIME_BOOT_REL)
    boot_orig = boot_path.read_bytes()
    boot_new, boot_changed = patch_runtime_boot(boot_orig.decode("utf-8"))
    row = {"rel": RUNTIME_BOOT_REL, "existed": True,
           "old_sha256": sha(boot_orig), "changed": boot_changed}
    (backup_root / "files" / RUNTIME_BOOT_REL).parent.mkdir(parents=True, exist_ok=True)
    (backup_root / "files" / RUNTIME_BOOT_REL).write_bytes(boot_orig)
    if boot_changed:
        _atomic_write(boot_path, boot_new.encode("utf-8"),
                      stat.S_IMODE(boot_path.stat().st_mode))
        row["new_sha256"] = sha(boot_new.encode("utf-8"))
        changed.append(RUNTIME_BOOT_REL)
    rows.append(row)
    # 2. reconciler module
    src = Path(fix_source)
    data = src.read_bytes()
    compile(data.decode("utf-8"), str(src), "exec")
    fix_path = _target(root, FIX_REL)
    existed = fix_path.is_file()
    old = fix_path.read_bytes() if existed else b""
    if existed:
        (_backup_target(backup_root, FIX_REL)).write_bytes(old)
    row = {"rel": FIX_REL, "existed": existed, "old_sha256": sha(old) if existed else None,
           "new_sha256": sha(data), "changed": old != data}
    if old != data:
        _atomic_write(fix_path, data, 0o755)
        changed.append(FIX_REL)
    rows.append(row)
    manifest = {"schema": "sonicpad-phase3g-virtual-sdcard-hotfix/1",
                "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "backup_root": str(backup_root), "rows": rows}
    (backup_root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"ok": True, "changed": changed, "manifest": manifest, "verify": verify(root)}


def _backup_target(backup_root, rel):
    p = Path(backup_root) / "files" / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def verify(root):
    root = str(root)
    rows = []
    boot = _target(root, RUNTIME_BOOT_REL)
    try:
        text = boot.read_text("utf-8")
        rows.append({"rel": RUNTIME_BOOT_REL,
                     "ok": text.count(HOOK_BLOCK) == 1,
                     "sha256": sha(text.encode("utf-8"))})
    except Exception as exc:
        rows.append({"rel": RUNTIME_BOOT_REL, "ok": False, "reason": str(exc)})
    fp = _target(root, FIX_REL)
    try:
        s = fp.read_text("utf-8")
        compile(s, str(fp), "exec")
        rows.append({"rel": FIX_REL, "ok": "def apply(" in s and "all four" in s,
                     "sha256": sha(s.encode("utf-8"))})
    except Exception as exc:
        rows.append({"rel": FIX_REL, "ok": False, "reason": str(exc)})
    return {"ok": all(r["ok"] for r in rows), "files": rows}


def rollback(root, backup_root):
    backup_root = Path(backup_root)
    manifest = json.loads((backup_root / "manifest.json").read_text("utf-8"))
    for row in manifest["rows"]:
        target = _target(root, row["rel"])
        if row.get("existed"):
            backup = backup_root / "files" / row["rel"]
            data = backup.read_bytes()
            mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else 0o755
            _atomic_write(target, data, mode)
        else:
            if target.exists():
                target.unlink()
    return {"ok": True}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("apply", "verify", "rollback"))
    ap.add_argument("--root", default="/")
    ap.add_argument("--fix-source", default=None)
    ap.add_argument("--backup-root", default=None)
    ap.add_argument("--allow-unverified-target", action="store_true")
    args = ap.parse_args(argv)
    if args.action == "apply":
        if not args.fix_source:
            ap.error("--fix-source is required for apply")
        result = apply(args.root, args.fix_source, args.backup_root, args.allow_unverified_target)
    elif args.action == "verify":
        result = verify(args.root)
    else:
        if not args.backup_root:
            ap.error("--backup-root is required for rollback")
        result = rollback(args.root, args.backup_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
