#!/usr/bin/env python3
"""Install the Creality multi-printer compatibility layer (rootfs or live RC7).

Restores the stock 1.0.6.54.20 multi-printer file/API contracts on the
upstream-Klipper/Moonraker RC7 runtime:

* native ``/machine/multi_machine`` and ``/machine/get_machine_info`` endpoints
  via a Moonraker sitecustomize import hook (release tree untouched);
* accurate ``printer{1..4}_stat`` status files via a procd service;
* fail-closed batch ``multi_print`` target guard in the original Django
  process;
* refreshes the overlay-managed manifest/payload/ledger for the changed
  managed init scripts and for the previous BootGuide health/runtime fixes so
  overlay migration no longer fails after reboot.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3j_bootguide_hotfix as bgh  # noqa: E402

MULTIPRINTER_REL = "usr/lib/sonicpad/phase3k_multiprinter.py"
MOONRAKER_DIR_REL = "usr/lib/sonicpad/moonraker_compat"
MOONRAKER_COMPAT_REL = MOONRAKER_DIR_REL + "/phase3k_moonraker_compat.py"
MOONRAKER_M2_COMPAT_REL = MOONRAKER_DIR_REL + "/phase3m2_moonraker_compat.py"
MOONRAKER_SITECUSTOMIZE_REL = MOONRAKER_DIR_REL + "/sitecustomize.py"
PRINTER_LIST_REL = MOONRAKER_DIR_REL + "/printer_list.py"
INIT_REL = "etc/init.d/sonicpad-multiprinter"
RCD_REL = "etc/rc.d/S54sonicpad-multiprinter"
RCD_TARGET = "../init.d/sonicpad-multiprinter"
MANAGE_REL = "usr/share/klipper-brain/CrealityPrint/manage.py"
MOONRAKER_INITS = [
    "etc/init.d/moonraker_service",
    "etc/init.d/moonraker_service.2",
    "etc/init.d/moonraker_service.3",
    "etc/init.d/moonraker_service.4",
]
OVERLAY_MANIFEST_REL = "usr/lib/sonicpad/overlay-managed/current/manifest.json"
OVERLAY_PAYLOAD_REL = "usr/lib/sonicpad/overlay-managed/current"
OVERLAY_DIR_REL = "usr/lib/sonicpad/overlay-managed/current"
OVERLAY_MIGRATION_REL = "usr/lib/sonicpad/phase3h_overlay_migration.py"
OVERLAY_LEDGER_REL = "mnt/UDISK/sonicpad/state/overlay-migration.json"
PYTHONPATH_PREFIX = "/usr/lib/sonicpad/moonraker_compat:"
PYTHONPATH_ANCHOR = "PYTHONPATH=$CURRENT/site/guard:"
INIT_SCRIPT = '''#!/bin/sh /etc/rc.common
# Creality multi-printer status files (printer1..4_stat) restored on RC7.
# Stock 1.0.6.54.20 Klipper wrote 0/1/2 on boot, MCU connect, ready, shutdown
# and print start/end.  On RC7 the upstream Klipper lacks that Creality patch,
# so this small service maintains the same file contract from live state.
START=54
STOP=05
USE_PROCD=1

start_service() {
    i=0
    while [ ! -f /mnt/UDISK/sonicpad/state/runtime-ready ] && [ "$i" -lt 300 ]; do
        sleep 1
        i=$((i + 1))
    done
    [ -f /mnt/UDISK/sonicpad/state/runtime-ready ] || return 1
    [ -x /usr/bin/python3.7 ] || return 1
    [ -f /usr/lib/sonicpad/phase3k_multiprinter.py ] || return 1
    procd_open_instance
    procd_set_param respawn
    procd_set_param env HOME=/root PATH=/usr/sbin:/usr/bin:/sbin:/bin PYTHONDONTWRITEBYTECODE=1
    procd_set_param command /usr/bin/python3.7 -B /usr/lib/sonicpad/phase3k_multiprinter.py --udisk /mnt/UDISK daemon --interval 0.8
    procd_close_instance
}
'''
STAGE_FILES = {
    "phase3k_multiprinter.py": MULTIPRINTER_REL,
    "phase3k_moonraker_compat.py": MOONRAKER_COMPAT_REL,
    "phase3m2_moonraker_compat.py": MOONRAKER_M2_COMPAT_REL,
    "phase3k_printer_list.py": PRINTER_LIST_REL,
    "phase3k_moonraker_sitecustomize.py": MOONRAKER_SITECUSTOMIZE_REL,
}


def sha(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()


def _target(root, rel):
    return Path(root) / rel.lstrip("/")


def _atomic_write(path, data, mode):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".phase3k.%d" % os.getpid())
    try:
        with open(str(tmp), "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(str(tmp), mode)
        os.replace(str(tmp), str(path))
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def patch_moonraker_init(text):
    if PYTHONPATH_PREFIX in text:
        return text, False
    if text.count(PYTHONPATH_ANCHOR) != 1:
        raise ValueError("Moonraker init PYTHONPATH anchor not found exactly once")
    return text.replace(
        PYTHONPATH_ANCHOR,
        "PYTHONPATH=" + PYTHONPATH_PREFIX + "$CURRENT/site/guard:", 1), True


def _stage_ops(stage):
    stage = Path(stage)
    ops = {}
    for src_name, rel in STAGE_FILES.items():
        src = stage / src_name
        if not src.is_file():
            raise ValueError("staging file missing: " + str(src))
        data = src.read_bytes()
        if src_name.endswith(".py"):
            compile(data.decode("utf-8"), str(src), "exec")
        ops[rel] = (data, 0o644)
    ops[INIT_REL] = (INIT_SCRIPT.encode("utf-8"), 0o755)
    return ops


def _overlay_module(root):
    path = _target(root, OVERLAY_MIGRATION_REL)
    spec = importlib.util.spec_from_file_location("phase3k_overlay_migration", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def refresh_overlay_manifest(root, upper="/overlay/upper"):
    """Make the persisted overlay ledger/manifest truthful after our changes.

    The previous BootGuide hotfix changed two managed upper files without
    refreshing overlay-managed/current, so every RC7 boot logged an overlay
    migration verification error.  Rebuild desired entries/payloads from the
    actual upper files (including the patched Moonraker init scripts), then
    invoke the device's own overlay migrator so the ledger is verified anew.
    """
    root = Path(root)
    manifest_path = _target(root, OVERLAY_MANIFEST_REL)
    payload_dir = _target(root, OVERLAY_PAYLOAD_REL)
    upper = Path(upper)
    doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    if doc.get("schema") != "sonicpad-overlay-managed/1":
        raise ValueError("unexpected overlay manifest schema")
    old_digest = sha(manifest_path.read_bytes())
    changed = []
    for rel, rec in doc.get("files", {}).items():
        up = upper / rel
        merged = root / rel
        if not up.is_file():
            continue
        data = merged.read_bytes()
        mode = stat.S_IMODE(merged.stat().st_mode)
        old_desired = rec.get("desired_sha256")
        old_upper = sha(up.read_bytes())
        desired = sha(data)
        if old_desired and old_desired not in rec.setdefault("known_shadow_sha256", []):
            rec["known_shadow_sha256"].append(old_desired)
        if old_upper not in rec.setdefault("known_shadow_sha256", []):
            rec["known_shadow_sha256"].append(old_upper)
        rec["desired_sha256"] = desired
        rec["desired_bytes"] = len(data)
        rec["mode"] = "%04o" % mode
        dest = payload_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        os.chmod(str(dest), mode)
        changed.append({"rel": rel, "old_desired": old_desired, "new_desired": desired})
    doc["created_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    new_bytes = (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _atomic_write(manifest_path, new_bytes, 0o644)
    mig = _overlay_module(root)
    result = mig.apply(
        root=str(root), upper=str(upper), manifest_path=str(manifest_path),
        payload_dir=str(payload_dir),
        state_dir=str(_target(root, "mnt/UDISK/sonicpad/state")))
    return {"old_manifest_sha256": old_digest,
            "new_manifest_sha256": sha(new_bytes),
            "changed": changed, "apply": {
                k: result.get(k) for k in ("ok", "status", "manifest_sha256",
                                           "changed", "rootfs_version",
                                           "runtime_version")}}


def apply(root, stage, backup_root=None, refresh_overlay=True,
          upper="/overlay/upper"):
    root = Path(root)
    stage = Path(stage)
    if backup_root is None:
        backup_root = _target(root, "mnt/UDISK/sonicpad/recovery-backups") / (
            "multiprinter-compat-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
    backup_root = Path(backup_root)
    backup_root.mkdir(parents=True, exist_ok=False)
    ops = _stage_ops(stage)
    # Patch the four Moonraker init scripts (preserve their RC4 slot-A guard).
    for rel in MOONRAKER_INITS:
        path = _target(root, rel)
        if not path.is_file():
            raise ValueError("Moonraker init script missing: " + rel)
        text = path.read_text(encoding="utf-8")
        new_text, changed = patch_moonraker_init(text)
        if changed:
            ops[rel] = (new_text.encode("utf-8"), stat.S_IMODE(path.stat().st_mode))
    # manage.py wrapper now includes both the BootGuide and multi-printer guards.
    ops[MANAGE_REL] = (bgh.MANAGE_WRAPPER.encode("utf-8"), 0o644)
    # Remove no-op ops; init script and wrapper always installed.
    final_ops = {}
    for rel, (data, mode) in ops.items():
        path = _target(root, rel)
        if path.is_file() and path.read_bytes() == data:
            continue
        final_ops[rel] = (data, mode)
    rows = []
    old_rcd = None
    rcd = _target(root, RCD_REL)
    if os.path.lexists(str(rcd)):
        old_rcd = {"kind": "symlink" if rcd.is_symlink() else "file",
                   "target": os.readlink(str(rcd)) if rcd.is_symlink() else None,
                   "bytes": None if rcd.is_symlink() else rcd.read_bytes()}
    # Back up every existing file we will touch, plus overlay state directories.
    for rel in sorted(final_ops):
        path = _target(root, rel)
        existed = path.is_file()
        old = path.read_bytes() if existed else b""
        dest = backup_root / "files" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if existed:
            dest.write_bytes(old)
            os.chmod(str(dest), stat.S_IMODE(path.stat().st_mode))
        rows.append({"rel": rel, "existed": existed,
                     "old_sha256": sha(old) if existed else None,
                     "new_sha256": sha(final_ops[rel][0]),
                     "mode": "%04o" % final_ops[rel][1]})
    overlay_dir = _target(root, OVERLAY_DIR_REL)
    if refresh_overlay and overlay_dir.is_dir():
        shutil.copytree(str(overlay_dir), str(backup_root / "overlay-managed-current"))
    ledger = _target(root, OVERLAY_LEDGER_REL)
    if refresh_overlay and ledger.is_file():
        dest = backup_root / "state" / "overlay-migration.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(ledger), str(dest))
    manifest = {
        "schema": "sonicpad-phase3k-multiprinter-hotfix/1",
        "status": "in_progress",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "backup_root": str(backup_root),
        "rows": rows,
        "rc_d": old_rcd,
        "overlay_refresh": bool(refresh_overlay),
    }
    (backup_root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    try:
        for rel, (data, mode) in sorted(final_ops.items()):
            _atomic_write(_target(root, rel), data, mode)
        # rc.d symlink for the new service.
        rcd.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(str(rcd)):
            if rcd.is_symlink() and os.readlink(str(rcd)) == RCD_TARGET:
                pass
            else:
                if rcd.is_dir() and not rcd.is_symlink():
                    raise ValueError("unexpected directory at rc.d path")
                rcd.unlink()
                os.symlink(RCD_TARGET, str(rcd))
        else:
            os.symlink(RCD_TARGET, str(rcd))
        overlay_result = None
        if refresh_overlay and _target(root, OVERLAY_MANIFEST_REL).is_file():
            overlay_result = refresh_overlay_manifest(root, upper=upper)
        manifest["status"] = "applied"
        manifest["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        manifest["overlay_result"] = overlay_result
        (backup_root / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return {"ok": True, "changed": sorted(final_ops),
                "backup_root": str(backup_root),
                "overlay": overlay_result,
                "verify": verify(root)}
    except BaseException as exc:
        try:
            rollback(root, backup_root)
        except Exception:
            pass
        manifest["status"] = "rolled_back"
        manifest["reason"] = "%s: %s" % (type(exc).__name__, exc)
        (backup_root / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        raise


def verify(root):
    root = Path(root)
    rows = []
    for rel, marker in ((MULTIPRINTER_REL, "class SonicPadMultiPrinterSafetyMiddleware"),
                        (MOONRAKER_COMPAT_REL, "def patch_machine_module"),
                        (MOONRAKER_M2_COMPAT_REL, "def patch_history_module"),
                        (MOONRAKER_SITECUSTOMIZE_REL, "_CrealityMachineFinder"),
                        (PRINTER_LIST_REL, "PRINTER_LIST")):
        p = _target(root, rel)
        try:
            text = p.read_text(encoding="utf-8")
            compile(text, str(p), "exec")
            rows.append({"rel": rel, "ok": marker in text, "sha256": sha(p.read_bytes())})
        except Exception as exc:
            rows.append({"rel": rel, "ok": False, "reason": str(exc)})
    try:
        text = _target(root, INIT_REL).read_text(encoding="utf-8")
        ok = "phase3k_multiprinter.py" in text and os.access(str(_target(root, INIT_REL)), os.X_OK)
        rows.append({"rel": INIT_REL, "ok": ok, "sha256": sha(text.encode("utf-8"))})
    except Exception as exc:
        rows.append({"rel": INIT_REL, "ok": False, "reason": str(exc)})
    rcd = _target(root, RCD_REL)
    rows.append({"rel": RCD_REL, "ok": rcd.is_symlink() and os.readlink(str(rcd)) == RCD_TARGET})
    for rel in MOONRAKER_INITS:
        try:
            text = _target(root, rel).read_text(encoding="utf-8")
            ok = text.count(PYTHONPATH_PREFIX) == 1 and "PYTHONPATH=" + PYTHONPATH_PREFIX in text
            rows.append({"rel": rel, "ok": ok})
        except Exception as exc:
            rows.append({"rel": rel, "ok": False, "reason": str(exc)})
    try:
        text = _target(root, MANAGE_REL).read_text(encoding="utf-8")
        ok = ("SonicPadBootGuideConfigMiddleware" in text and
              "SonicPadMultiPrinterSafetyMiddleware" in text)
        rows.append({"rel": MANAGE_REL, "ok": ok})
    except Exception as exc:
        rows.append({"rel": MANAGE_REL, "ok": False, "reason": str(exc)})
    return {"ok": all(r["ok"] for r in rows), "files": rows}


def install_rootfs(tree):
    """Build-time install into a rootfs tree; MUST run before overlay.write_manifest."""
    tree = Path(tree)
    lib = tree / "usr/lib/sonicpad"
    moon = tree / MOONRAKER_DIR_REL
    moon.mkdir(parents=True, exist_ok=True)
    lib.mkdir(parents=True, exist_ok=True)
    for src, rel in (
        (HERE / "phase3k_multiprinter.py", MULTIPRINTER_REL),
        (HERE / "phase3k_moonraker_compat.py", MOONRAKER_COMPAT_REL),
        (HERE / "phase3m2_moonraker_compat.py", MOONRAKER_M2_COMPAT_REL),
        (HERE / "phase3k_printer_list.py", PRINTER_LIST_REL),
        (HERE / "phase3k_moonraker_sitecustomize.py", MOONRAKER_SITECUSTOMIZE_REL),
    ):
        dest = tree / rel
        shutil.copy2(str(src), str(dest))
        dest.chmod(0o644)
    init = tree / INIT_REL
    init.parent.mkdir(parents=True, exist_ok=True)
    init.write_text(INIT_SCRIPT, encoding="utf-8")
    init.chmod(0o755)
    rcd = tree / RCD_REL
    rcd.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(str(rcd)):
        rcd.unlink()
    os.symlink(RCD_TARGET, str(rcd))
    for rel in MOONRAKER_INITS:
        path = tree / rel
        text, changed = patch_moonraker_init(path.read_text(encoding="utf-8"))
        if changed:
            path.write_text(text, encoding="utf-8")
            path.chmod(stat.S_IMODE(path.stat().st_mode) | 0o755)
    manage = tree / MANAGE_REL
    manage.parent.mkdir(parents=True, exist_ok=True)
    manage.write_bytes(bgh.MANAGE_WRAPPER.encode("utf-8"))
    manage.chmod(0o644)
    return verify(tree)


def rollback(root, backup_root):
    root = Path(root)
    backup_root = Path(backup_root)
    manifest = json.loads((backup_root / "manifest.json").read_text(encoding="utf-8"))
    for row in manifest.get("rows", []):
        target = _target(root, row["rel"])
        if row.get("existed"):
            src = backup_root / "files" / row["rel"]
            _atomic_write(target, src.read_bytes(),
                          stat.S_IMODE(src.stat().st_mode))
        else:
            if target.exists() or target.is_symlink():
                target.unlink()
    rcd = _target(root, RCD_REL)
    old_rcd = manifest.get("rc_d")
    try:
        if os.path.lexists(str(rcd)):
            rcd.unlink()
        if old_rcd:
            if old_rcd.get("kind") == "symlink":
                os.symlink(old_rcd["target"], str(rcd))
            else:
                _atomic_write(rcd, old_rcd["bytes"] or b"", 0o755)
    except OSError:
        pass
    overlay_backup = backup_root / "overlay-managed-current"
    if manifest.get("overlay_refresh") and overlay_backup.is_dir():
        current = _target(root, OVERLAY_DIR_REL)
        if current.exists():
            shutil.rmtree(str(current), ignore_errors=True)
        shutil.copytree(str(overlay_backup), str(current))
    ledger_backup = backup_root / "state" / "overlay-migration.json"
    if manifest.get("overlay_refresh") and ledger_backup.is_file():
        _atomic_write(_target(root, OVERLAY_LEDGER_REL),
                      ledger_backup.read_bytes(), 0o600)
    manifest["status"] = "rolled_back"
    manifest["rolled_back_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    (backup_root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"ok": True, "backup_root": str(backup_root)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("apply", "verify", "rollback"))
    ap.add_argument("--root", default="/")
    ap.add_argument("--stage", default=None)
    ap.add_argument("--backup-root", default=None)
    ap.add_argument("--no-overlay-refresh", action="store_true")
    ap.add_argument("--upper", default="/overlay/upper")
    args = ap.parse_args(argv)
    if args.action == "apply":
        if not args.stage:
            ap.error("--stage is required")
        result = apply(args.root, args.stage, args.backup_root,
                       refresh_overlay=not args.no_overlay_refresh,
                       upper=args.upper)
    elif args.action == "verify":
        result = verify(args.root)
    else:
        if not args.backup_root:
            ap.error("--backup-root is required")
        result = rollback(args.root, args.backup_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
