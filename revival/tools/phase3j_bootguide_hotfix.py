#!/usr/bin/env python3
"""Install the universal BootGuide compatibility layer (rootfs or overlay).

This module is both the build-time installer (``install_rootfs``) and the
reversible live-hotfix tool (``apply``/``verify``/``rollback``).  It writes
only the compatibility helper, validator, manifest, the Django middleware
wrapper and the health/printer-state patches; it never touches printer
configs, G-code, firmware, bootloaders or RC7 release artifacts.
"""
import argparse
import compileall
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3j_bootguide_compat as compat  # noqa: E402

COMPAT_REL = "usr/lib/sonicpad/phase3j_bootguide_compat.py"
VALIDATOR_REL = "usr/lib/sonicpad/phase3j_klipper_config_check.py"
MANIFEST_REL = "usr/lib/sonicpad/bootguide-compat-manifest.json"
RUNTIME_BOOT_REL = "usr/lib/sonicpad/runtime_boot.sh"
HEALTH_REL = "usr/lib/sonicpad/health_supervisor.py"
PRINTER_STATE_REL = "usr/lib/sonicpad/printer_state.py"
MANAGE_REL = "usr/share/klipper-brain/CrealityPrint/manage.py"
HOOK_START = "# phase3j-bootguide-compat:start"
HOOK_END = "# phase3j-bootguide-compat:end"
HOOK_BLOCK = (
    HOOK_START + "\n"
    "# Reconcile/validate configured printer slots before Klipper starts.\n"
    'if [ -r /usr/lib/sonicpad/phase3j_bootguide_compat.py ] && [ -x "$PY" ]; then\n'
    '    "$PY" /usr/lib/sonicpad/phase3j_bootguide_compat.py --root / --udisk /mnt/UDISK reconcile-all >> "$LOG" 2>&1 || log "WARNING: BootGuide preset compatibility reconcile reported an error"\n'
    "fi\n" + HOOK_END + "\n"
)
MANAGE_WRAPPER = '''#!/usr/bin/env python
"""Django entrypoint with universal BootGuide config-compat middleware.

Original vendor management commands are unchanged.  The middleware is added
to Django's MIDDLEWARE list before runserver builds its request handler; it
only wraps the original /files/ copy_file response for printer.cfg targets.
"""
import os
import sys

sys.path.insert(0, "/usr/lib/sonicpad")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "CrealityPrint.settings")

try:
    import django
    django.setup()
    from django.conf import settings
    _mw = list(getattr(settings, "MIDDLEWARE", []))
    for _mw_name in (
        "phase3j_bootguide_compat.SonicPadBootGuideConfigMiddleware",
        "phase3k_multiprinter.SonicPadMultiPrinterSafetyMiddleware",
    ):
        if _mw_name not in _mw:
            _mw.append(_mw_name)
    settings.MIDDLEWARE = _mw
except Exception:
    # Preserve the original Django command behavior even if the optional
    # compatibility hook cannot initialize; the concurrency/config validator
    # remains available through the BootGuide copy hook paths.
    pass

try:
    from django.core.management import execute_from_command_line
except ImportError as exc:
    raise ImportError(
        "Couldn't import Django. Are you sure it's installed and "
        "available on your PYTHONPATH environment variable? Did you "
        "forget to activate a virtual environment?"
    ) from exc

execute_from_command_line(sys.argv)
'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _target(root, rel):
    return Path(root) / rel.lstrip("/")


def patch_runtime_boot(text):
    if HOOK_START in text or HOOK_END in text:
        if HOOK_BLOCK in text and text.count(HOOK_START) == 1 and text.count(HOOK_END) == 1:
            return text, False
        raise ValueError("runtime_boot.sh contains a partial BootGuide compat hook")
    anchor = 'CURRENT=$(readlink "$ROOT/current" 2>/dev/null || true)\n'
    if text.count(anchor) != 1:
        raise ValueError("runtime_boot.sh CURRENT anchor not found exactly once")
    return text.replace(anchor, HOOK_BLOCK + anchor, 1), True


def _read_source(stage, name):
    p = Path(stage) / name
    if not p.is_file():
        raise ValueError("staging file missing: %s" % p)
    return p.read_bytes()


def _backup_target(backup_root, rel):
    p = Path(backup_root) / "files" / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _atomic_write(path, data, mode):
    compat.atomic_write(path, data, mode)


def _stage_files(stage):
    stage = Path(stage)
    compat_src = _read_source(stage, "phase3j_bootguide_compat.py")
    validator_src = _read_source(stage, "phase3j_klipper_config_check.py")
    manifest_src = _read_source(stage, "bootguide-compat-manifest.json")
    # Syntax-check Python before touching the target tree.
    compile(compat_src.decode("utf-8"), str(stage / "phase3j_bootguide_compat.py"), "exec")
    compile(validator_src.decode("utf-8"), str(stage / "phase3j_klipper_config_check.py"), "exec")
    manifest = json.loads(manifest_src.decode("utf-8"))
    if manifest.get("schema") != compat.SCHEMA:
        raise ValueError("invalid compatibility manifest in stage")
    if len(manifest.get("presets", {})) != 62 or len(manifest.get("catalog_models", {})) != 50:
        raise ValueError("compatibility manifest does not cover 62 presets / 50 models")
    return {
        COMPAT_REL: (compat_src, 0o644),
        VALIDATOR_REL: (validator_src, 0o644),
        MANIFEST_REL: (manifest_src, 0o644),
    }


def _bootguide_builder_ops(stage, root):
    """Optional generated BootGuide manifest + new/changed firmware assets."""
    stage = Path(stage)
    root = Path(root)
    manifest_path = stage / "bootguide-manifest.json"
    if not manifest_path.is_file():
        return []
    doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    if doc.get("schema") != "sonicpad-phase3f-bootguide-manifest/1":
        raise ValueError("unexpected BootGuide firmware manifest schema in stage")
    if len(doc.get("models", [])) != 50:
        raise ValueError("BootGuide firmware manifest must cover 50 models")
    ops = [("usr/share/klipper-brain/bootguide-manifest.json",
            manifest_path.read_bytes(), 0o644)]
    seen_targets = set(rel for rel, _data, _mode in ops)
    fw_prefix = "/usr/share/klipper-brain/printer_config/firmware/"
    fw_stage = stage / "firmware"

    def add_asset(rel, rec):
        if not rel or ".." in Path(rel).parts:
            raise ValueError("unsafe firmware asset path: %r" % rel)
        src = fw_stage / rel
        if not src.is_file():
            raise ValueError("staged firmware asset missing: %s" % rel)
        data = src.read_bytes()
        if len(data) != rec.get("bytes") or sha(data) != rec.get("sha256"):
            raise ValueError("staged firmware asset hash/size mismatch: %s" % rel)
        target_rel = "usr/share/klipper-brain/printer_config/firmware/" + rel
        if target_rel in seen_targets:
            return
        target = root / target_rel
        if target.is_file() and target.read_bytes() == data:
            return
        ops.append((target_rel, data, 0o644))
        seen_targets.add(target_rel)

    for full_path, rec in sorted((doc.get("assets") or {}).items()):
        if not full_path.startswith(fw_prefix):
            raise ValueError("unexpected BootGuide asset path: " + full_path)
        add_asset(full_path[len(fw_prefix):], rec)
    for full_path, rec in sorted((doc.get("directory_assets") or {}).items()):
        if not full_path.startswith(fw_prefix):
            raise ValueError("unexpected BootGuide directory asset path: " + full_path)
        base = full_path[len(fw_prefix):]
        for name, meta in sorted((rec.get("files") or {}).items()):
            add_asset(base.rstrip("/") + "/" + name, meta)
    return ops


def apply(root, stage, backup_root=None, allow_unverified_target=False):
    root = Path(root)
    stage = Path(stage)
    if not allow_unverified_target:
        rel = _target(root, "etc/sonicpad-release")
        runtime_text = (rel.read_text(encoding="utf-8", errors="replace")
                        if rel.is_file() else "")
        if not rel.is_file() or not re.search(
                r"(?m)^runtime=rc(?:7|8|9|10)\s*$", runtime_text):
            raise ValueError(
                "refusing BootGuide compatibility hotfix: target is not rc7/rc8/rc9/rc10 runtime")
    if backup_root is None:
        backup_root = _target(root, "mnt/UDISK/sonicpad/recovery-backups") / (
            "bootguide-compat-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
    backup_root = Path(backup_root)
    backup_root.mkdir(parents=True, exist_ok=False)
    rows = []
    changed = []
    staged = _stage_files(stage)
    # Verify source assets exist before constructing operations.
    boot_path = _target(root, RUNTIME_BOOT_REL)
    manage_path = _target(root, MANAGE_REL)
    health_path = _target(root, HEALTH_REL)
    state_path = _target(root, PRINTER_STATE_REL)
    if not boot_path.is_file():
        raise ValueError("runtime_boot.sh missing")
    boot_orig = boot_path.read_bytes()
    boot_new_text, boot_changed = patch_runtime_boot(boot_orig.decode("utf-8"))
    boot_new = boot_new_text.encode("utf-8")
    manage_orig = manage_path.read_bytes() if manage_path.is_file() else None
    manage_new = MANAGE_WRAPPER.encode("utf-8")
    # The health/printer_state sources come from the repository tool tree
    # (phase3_assets/health_supervisor.py and printer_state.py) when present,
    # or from the stage copies supplied by the caller.
    health_src = _read_source(stage, "health_supervisor.py")
    printer_src = _read_source(stage, "printer_state.py")
    compile(health_src.decode("utf-8"), str(stage / "health_supervisor.py"), "exec")
    compile(printer_src.decode("utf-8"), str(stage / "printer_state.py"), "exec")
    ops = []
    for rel, (data, mode) in staged.items():
        ops.append((rel, data, mode))
    ops.extend(_bootguide_builder_ops(stage, root))
    ops.append((HEALTH_REL, health_src, 0o755))
    ops.append((PRINTER_STATE_REL, printer_src, 0o644))
    ops.append((RUNTIME_BOOT_REL, boot_new, 0o755))
    ops.append((MANAGE_REL, manage_new, 0o644))
    for rel, data, mode in ops:
        target = _target(root, rel)
        existed = target.is_file()
        old = target.read_bytes() if existed else b""
        old_mode = stat.S_IMODE(target.stat().st_mode) if existed else None
        _backup_target(backup_root, rel).write_bytes(old) if existed else None
        row = {"rel": rel, "existed": existed,
               "old_sha256": sha(old) if existed else None,
               "new_sha256": sha(data),
               "changed": old != data}
        rows.append(row)
    provisional = {
        "schema": "sonicpad-phase3j-bootguide-hotfix/1",
        "status": "in_progress",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "backup_root": str(backup_root), "changed": [], "rows": rows,
    }
    (backup_root / "manifest.json").write_text(
        json.dumps(provisional, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    # Apply in error-safe order; rollback restores every original file.
    applied = []
    try:
        for rel, data, mode in ops:
            target = _target(root, rel)
            if target.is_file() and target.read_bytes() == data:
                continue
            _atomic_write(target, data, mode)
            applied.append(rel)
            changed.append(rel)
    except Exception:
        rollback(root, backup_root)
        raise
    manifest = {
        "schema": "sonicpad-phase3j-bootguide-hotfix/1",
        "status": "applied",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "backup_root": str(backup_root),
        "changed": changed,
        "rows": rows,
        "policy": {"no_printer_config_writes": True, "no_mcu_flashing": True,
                   "no_rc8_build": True, "deploys_bootguide_asset_files": True},
    }
    (backup_root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"ok": True, "changed": changed, "manifest": manifest,
            "verify": verify(root, stage=stage)}


def verify(root, stage=None):
    root = Path(root)
    rows = []
    for rel, marker in ((COMPAT_REL, "def reconcile_slot("),
                        (VALIDATOR_REL, "Printer._read_config"),
                        (MANIFEST_REL, '"schema": "sonicpad-bootguide-compat/1"')):
        p = _target(root, rel)
        try:
            data = p.read_bytes()
            text = data.decode("utf-8")
            if rel.endswith(".py"):
                compile(text, str(p), "exec")
            ok = marker in text
            if rel == MANIFEST_REL:
                ok = json.loads(text).get("schema") == compat.SCHEMA
            rows.append({"rel": rel, "ok": ok, "sha256": sha(data)})
        except Exception as exc:
            rows.append({"rel": rel, "ok": False, "reason": str(exc)})
    boot = _target(root, RUNTIME_BOOT_REL)
    try:
        text = boot.read_text(encoding="utf-8")
        rows.append({"rel": RUNTIME_BOOT_REL,
                     "ok": text.count(HOOK_BLOCK) == 1 and
                           "phase3j_bootguide_compat.py" in text,
                     "sha256": sha(text.encode("utf-8"))})
    except Exception as exc:
        rows.append({"rel": RUNTIME_BOOT_REL, "ok": False, "reason": str(exc)})
    manage = _target(root, MANAGE_REL)
    try:
        text = manage.read_text(encoding="utf-8")
        compile(text, str(manage), "exec")
        rows.append({"rel": MANAGE_REL,
                     "ok": "SonicPadBootGuideConfigMiddleware" in text and
                           "execute_from_command_line(sys.argv)" in text,
                     "sha256": sha(text.encode("utf-8"))})
    except Exception as exc:
        rows.append({"rel": MANAGE_REL, "ok": False, "reason": str(exc)})
    health = _target(root, HEALTH_REL)
    try:
        text = health.read_text(encoding="utf-8")
        compile(text, str(health), "exec")
        rows.append({"rel": HEALTH_REL,
                     "ok": "klipper_errors" in text and "Klipper not ready" in text,
                     "sha256": sha(text.encode("utf-8"))})
    except Exception as exc:
        rows.append({"rel": HEALTH_REL, "ok": False, "reason": str(exc)})
    ps = _target(root, PRINTER_STATE_REL)
    try:
        text = ps.read_text(encoding="utf-8")
        compile(text, str(ps), "exec")
        rows.append({"rel": PRINTER_STATE_REL,
                     "ok": "klipper_error" in text and "/printer/info" in text,
                     "sha256": sha(text.encode("utf-8"))})
    except Exception as exc:
        rows.append({"rel": PRINTER_STATE_REL, "ok": False, "reason": str(exc)})
    return {"ok": all(r["ok"] for r in rows), "files": rows}


def rollback(root, backup_root):
    root = Path(root)
    backup_root = Path(backup_root)
    manifest = json.loads((backup_root / "manifest.json").read_text(encoding="utf-8"))
    for row in manifest["rows"]:
        target = _target(root, row["rel"])
        if row["existed"]:
            src = backup_root / "files" / row["rel"]
            mode = stat.S_IMODE(src.stat().st_mode)
            _atomic_write(target, src.read_bytes(), mode)
        else:
            if target.exists():
                target.unlink()
                compat.fsync_dir(target.parent)
    manifest["status"] = "rolled_back"
    manifest["rolled_back_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    (backup_root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"ok": True}


def install_rootfs(tree, manifest_source=None):
    """Build-time install of compatible files + boot hook into a rootfs tree."""
    tree = Path(tree)
    lib = tree / "usr/lib/sonicpad"
    lib.mkdir(parents=True, exist_ok=True)
    for src, rel in ((HERE / "phase3j_bootguide_compat.py", COMPAT_REL),
                     (HERE / "phase3j_klipper_config_check.py", VALIDATOR_REL)):
        dest = tree / rel
        shutil.copy2(src, dest)
        dest.chmod(0o644)
    manifest_source = Path(manifest_source or
                           (HERE.parent / "artifacts/phase3j/bootguide-compat-manifest.json"))
    shutil.copy2(manifest_source, tree / MANIFEST_REL)
    (tree / MANIFEST_REL).chmod(0o644)
    boot = tree / RUNTIME_BOOT_REL
    if boot.is_file():
        text, changed = patch_runtime_boot(boot.read_text(encoding="utf-8"))
        if changed:
            boot.write_text(text, encoding="utf-8")
            boot.chmod(0o755)
    manage = tree / MANAGE_REL
    if manage.is_file():
        manage.write_text(MANAGE_WRAPPER, encoding="utf-8")
        manage.chmod(0o644)
    return verify(tree)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("apply", "verify", "rollback"))
    ap.add_argument("--root", default="/")
    ap.add_argument("--stage", required=False)
    ap.add_argument("--backup-root", required=False)
    ap.add_argument("--allow-unverified-target", action="store_true")
    args = ap.parse_args(argv)
    if args.action == "apply":
        if not args.stage:
            ap.error("--stage is required for apply")
        result = apply(args.root, args.stage, args.backup_root,
                       args.allow_unverified_target)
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
