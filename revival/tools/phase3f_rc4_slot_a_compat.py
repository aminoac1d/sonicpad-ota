#!/usr/bin/env python3
"""Preserve legacy slot A when the RC4 hotfix modifies the shared overlay.

The SonicPad's writable overlay (`/overlay/upper` on rootfs_data) is shared by
both A/B slots.  The persistent RC4 hotfix must patch klipper/moonraker init
scripts in that overlay for slot B, but slot A's rootfs uses the same file
names and its own `/etc/rc.d/S55*` symlinks.  Leaving bare RC4-patched scripts
in the overlay would change slot A's Klipper/Moonraker behavior.

This helper installs the byte-exact legacy slot-A init scripts (from the
Phase 1 rootfsA backup SHA-256 71341330...d9b6) under
`/usr/lib/sonicpad/legacy-a-init/` and prefixes each overlay RC4 init script
with a guard:

    if [ ! -f /etc/sonicpad-release ]; then
        exec /usr/lib/sonicpad/legacy-a-init/<name> "${action:-start}" "$@"
    fi

RC4 slot B has `/etc/sonicpad-release`, so its hotfixed scripts run unchanged.
Legacy slot A lacks that file, so its original init scripts run unchanged.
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

LEGACY_DIR = "/usr/lib/sonicpad/legacy-a-init"
LEGACY_HASHES = {
    "klipper_service": "48d2c7917f884626359cb2d9647fa8b6447088ee78f20e5196dc8129801d3cf3",
    "klipper_service.2": "b1eea9f67eccbfe416228f37a4603c6670e776d9198bef862fdd4bda7709be75",
    "klipper_service.3": "f25c6ee41eb7296cb745e4515d10801aa056b69c8477007f537a173f6830af73",
    "klipper_service.4": "98a7e6146003567202d4d5102800c142efbce429586ebe997e2c1525ddd52c29",
    "moonraker_service": "45fd781009064e7df59d4f88b1107bb943ee2ec6bcee87e9cc6a6688798db4c2",
    "moonraker_service.2": "6fec64573d5ae690901106f2af6265028e6ef92ba434d0bdfc2b3877310d8eb2",
    "moonraker_service.3": "19ac4f1f16d89892da1b465ca2daa07d41d66ed9a180cbf7e6e135459a5318d4",
    "moonraker_service.4": "5e448d6dc9d7960f5aafe09f9dfc3f363e5a7d7a8f9483c8d2ab88a140dac7c2",
}
NAMES = tuple(sorted(LEGACY_HASHES))
BEGIN = "# begin RC4 slot-A compatibility"
END = "# end RC4 slot-A compatibility"


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def guard_for(name, legacy_dir=LEGACY_DIR, release_marker="/etc/sonicpad-release"):
    return (
        BEGIN + "\n"
        "# Overlay is shared by slots A/B; preserve the original legacy slot-A init behavior.\n"
        "if [ ! -f %s ]; then\n"
        "    exec %s/%s \"${action:-start}\" \"$@\"\n"
        "fi\n"
        "%s\n" % (release_marker, legacy_dir.rstrip("/"), name, END)
    )


def add_guard(text, name, legacy_dir=LEGACY_DIR,
              release_marker="/etc/sonicpad-release"):
    if BEGIN in text or END in text:
        guard = guard_for(name, legacy_dir, release_marker)
        if text.count(BEGIN) == 1 and text.count(END) == 1 and text.count(guard) == 1:
            return text, True
        raise ValueError("%s: existing slot-A guard is unexpected" % name)
    lines = text.splitlines(keepends=True)
    if not lines or not lines[0].startswith("#!/bin/sh"):
        raise ValueError("%s: unexpected first line" % name)
    first = lines[0]
    if not first.endswith("\n"):
        first += "\n"
    return first + guard_for(name, legacy_dir, release_marker) + "".join(lines[1:]), False


def atomic_write(path, data, mode):
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=".compat-", dir=str(path.parent))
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


def load_legacy(legacy_dir):
    legacy_dir = Path(legacy_dir)
    files = {}
    for name in NAMES:
        path = legacy_dir / name
        if not path.is_file():
            raise ValueError("missing legacy init script: " + str(path))
        data = path.read_bytes()
        got = sha256_bytes(data)
        if got != LEGACY_HASHES[name]:
            raise ValueError("%s: legacy hash mismatch (%s != %s)" %
                             (name, got, LEGACY_HASHES[name]))
        files[name] = data
    return files


def check_rc4_target(root, allow_unverified_target=False):
    if allow_unverified_target:
        return
    release = Path(root) / "etc/sonicpad-release"
    if not release.is_file() or "runtime=rc4" not in release.read_text("utf-8"):
        raise ValueError("refusing slot-A compat: target is not the RC4 release")


def apply(root, legacy_dir, backup_root, allow_unverified_target=False):
    check_rc4_target(root, allow_unverified_target)
    files = load_legacy(legacy_dir)
    backup_root = Path(backup_root)
    backup_root.mkdir(parents=True, exist_ok=False)
    backup_files = backup_root / "files"
    records = []
    root = Path(root)
    legacy_dest = root / LEGACY_DIR.lstrip("/")
    legacy_dest.mkdir(parents=True, exist_ok=True)
    for name in NAMES:
        dest = legacy_dest / name
        atomic_write(dest, files[name], 0o755)
        records.append({"legacy": name, "bytes": len(files[name]),
                        "sha256": sha256_bytes(files[name]), "installed": True})
    changed = []
    for name in NAMES:
        path = root / "etc/init.d" / name
        if not path.is_file():
            raise ValueError("missing RC4 init script: " + str(path))
        text = path.read_text("utf-8")
        if text.count('[ "$i" -lt 300 ]') != 1:
            raise ValueError("%s: RC4 wait hotfix is not applied first" % name)
        guarded, already = add_guard(text, name)
        if not already:
            backup = backup_files / "etc/init.d" / name
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(text.encode("utf-8"))
            os.chmod(str(backup), stat.S_IMODE(path.stat().st_mode))
            atomic_write(path, guarded.encode("utf-8"), stat.S_IMODE(path.stat().st_mode))
            changed.append(name)
    manifest = {
        "schema": "sonicpad-phase3f-rc4-slot-a-compat/1",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "legacy_dir": LEGACY_DIR,
        "legacy_source": "Phase 1 rootfsA backup SHA-256 71341330b45102908ab219228a6e60eced9b21dcba163336f642ecc98af3d9b6",
        "legacy_files": records,
        "guarded_init_scripts": changed,
        "backup_root": str(backup_root),
    }
    (backup_root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def verify(root, legacy_dir=None):
    root = Path(root)
    rows = []
    expected_legacy = LEGACY_HASHES
    if legacy_dir is not None:
        files = load_legacy(legacy_dir)
        expected_legacy = {name: sha256_bytes(data) for name, data in files.items()}
    for name in NAMES:
        legacy_path = root / LEGACY_DIR.lstrip("/") / name
        legacy_ok = (legacy_path.is_file() and
                     sha256_bytes(legacy_path.read_bytes()) == expected_legacy[name])
        init_path = root / "etc/init.d" / name
        try:
            text = init_path.read_text("utf-8")
            guard = guard_for(name)
            guard_ok = (text.count(BEGIN) == 1 and text.count(END) == 1 and
                        text.count(guard) == 1 and text.count('[ "$i" -lt 300 ]') == 1)
            reason = None if guard_ok else "guard missing or wait not patched"
        except OSError as exc:
            guard_ok, reason = False, str(exc)
        rows.append({"name": name, "legacy_ok": legacy_ok, "guard_ok": guard_ok,
                     "reason": reason})
    return {"ok": all(r["legacy_ok"] and r["guard_ok"] for r in rows), "files": rows}


def rollback(root, backup_root):
    manifest = json.loads((Path(backup_root) / "manifest.json").read_text("utf-8"))
    restored = []
    for name in manifest["guarded_init_scripts"]:
        backup = Path(backup_root) / "files/etc/init.d" / name
        target = Path(root) / "etc/init.d" / name
        if backup.is_file():
            atomic_write(target, backup.read_bytes(), 0o755)
            restored.append(name)
    return {"ok": True, "restored": restored}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("apply", "verify", "status", "rollback"))
    ap.add_argument("--root", default="/")
    ap.add_argument("--legacy-dir",
                    default=str(Path(__file__).resolve().parent / "phase3f_legacy_a_init"))
    ap.add_argument("--backup-root", default=None)
    ap.add_argument("--allow-unverified-target", action="store_true")
    args = ap.parse_args(argv)
    if args.action == "apply":
        if not args.backup_root:
            ap.error("--backup-root is required for apply")
        result = apply(args.root, args.legacy_dir, args.backup_root,
                       args.allow_unverified_target)
    elif args.action in ("verify", "status"):
        result = verify(args.root, args.legacy_dir)
    else:
        if not args.backup_root:
            ap.error("--backup-root is required for rollback")
        result = rollback(args.root, args.backup_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
