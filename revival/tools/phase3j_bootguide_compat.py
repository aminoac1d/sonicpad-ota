#!/usr/bin/env python3
"""Universal BootGuide printer-config compatibility layer.

The original Creality BootGuide flow calls the vendor ``/files/ copy_file``
endpoint with a stock printer preset.  The vendor implementation adapts the
MCU serial path but only copies two companion files (``cx_printer.cfg`` and
``cx_gmcro.cfg``) and performs no Klipper-version validation.  This module
adds, without changing the original selection UI or model hardware data:

* a generated compatibility manifest covering every bundled preset and all
  fifty catalog models;
* deterministic, evidence-backed Klipper v0.14 migrations;
* transactional recursive helper installation into the actual target slot;
* validation with the real pinned Klipper v0.14 configuration loader before
  any BootGuide triggered service restart;
* a Django middleware hook that wraps the original ``/files/ copy_file``
  response so failures are reported through the original error dialog.

Python 3.7 compatible for the on-device vendor runtime; the real Klipper
validation runs in a short-lived release-Python subprocess.
"""
import argparse
import contextlib
import fcntl
import glob
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

SCHEMA = "sonicpad-bootguide-compat/1"
MANIFEST_REL = "usr/lib/sonicpad/bootguide-compat-manifest.json"
VALIDATOR_REL = "usr/lib/sonicpad/phase3j_klipper_config_check.py"
STATE_DIRNAME = "bootguide-compat"
TRANSACTION_SCHEMA = "sonicpad-bootguide-transaction/1"
DEFAULT_ROOT = "/"
DEFAULT_UDISK = "/mnt/UDISK"
DEFAULT_STOCK_CONFIG = "/usr/share/klipper-brain/printer_config/config"
SLOT_RE = re.compile(r"^printer_config(\d*)$")
BLOCKED_COMPATIBILITY = (
    "unsupported",
    "disabled_pending_safety",
    "excluded_test_fixture",
    "excluded_user_placeholder",
)


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fsync_dir(path):
    try:
        fd = os.open(str(path), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def atomic_write(path, data, mode=None):
    """Write bytes with temp-file + fsync + atomic replace in the target dir."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode is None:
        try:
            mode = stat.S_IMODE(path.stat().st_mode)
        except OSError:
            mode = 0o644
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp",
                               dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, str(path))
        fsync_dir(path.parent)
    finally:
        try:
            if os.path.exists(tmp):
                os.unlink(tmp)
        except OSError:
            pass


def write_json(path, obj):
    atomic_write(path, (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8"),
                 mode=0o644)


def load_manifest(path=None, root=DEFAULT_ROOT):
    if path is None:
        path = Path(root) / MANIFEST_REL
    path = Path(path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema") != SCHEMA:
        raise ValueError("unexpected BootGuide compatibility manifest schema")
    if not isinstance(doc.get("presets"), dict) or not isinstance(doc.get("catalog_models"), dict):
        raise ValueError("BootGuide compatibility manifest is incomplete")
    return doc


def _strip_comment(line):
    # Klipper strips '#' comments in its include parser.  Semicolon comments
    # are also accepted by configparser; avoid treating semicolons inside
    # quoted values specially (no stock preset relies on that).
    pos = line.find("#")
    if pos >= 0:
        line = line[:pos]
    return line


def parse_sections(text):
    """Return ordered section -> list of (key, value) without ignored comments."""
    sections = {}
    order = []
    cur = None
    last_key = None
    for raw in text.splitlines():
        line = _strip_comment(raw).strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip()
            if name.lower().startswith("include "):
                continue
            if name not in sections:
                sections[name] = []
                order.append(name)
            cur = name
            last_key = None
            continue
        if cur is None:
            continue
        if raw[:1].isspace() and last_key is not None:
            old = sections[cur][-1]
            sections[cur][-1] = (old[0], (old[1] + " " + line).strip())
            continue
        m = re.match(r"^([^:=]+?)\s*[:=]\s*(.*)$", line)
        if not m:
            continue
        key = m.group(1).strip()
        val = " ".join(m.group(2).split())
        sections[cur].append((key, val))
        last_key = key
    return sections


def config_fingerprint(text):
    """Fingerprint model-defining config content, ignoring vendor adaptations.

    BootGuide copy_file changes the main MCU serial, comments out the host
    rpi/adxl/resonance sections, and adds idle_timeout.  Those are deliberately
    normalised away so an already-registered slot can be identified without
    relying on the original filename or sidecar metadata.
    """
    sections = parse_sections(text)
    ignored = {"mcu rpi", "adxl345", "resonance_tester", "idle_timeout"}
    normalised = {}
    for name, opts in sections.items():
        key = " ".join(name.split())
        if key.lower() in ignored:
            continue
        norm_opts = []
        for k, v in opts:
            kl = k.lower()
            if key.lower() == "mcu" and kl == "serial":
                v = "<serial>"
            norm_opts.append((kl, v))
        normalised[key.lower()] = sorted(norm_opts)
    return sha_bytes(json.dumps(normalised, sort_keys=True,
                                separators=(",", ":")).encode("utf-8"))


def parse_includes(text):
    out = []
    for raw in text.splitlines():
        line = _strip_comment(raw).strip()
        m = re.match(r"^\[include\s+(.+?)\]\s*$", line, re.I)
        if m:
            out.append(m.group(1).strip().strip('"\''))
    return out


def include_closure_from_text(text, base_dir, seen=None):
    """Recursively resolve literal/glob [include] targets under base_dir."""
    base_dir = Path(base_dir)
    if seen is None:
        seen = set()
    found = []
    for spec in parse_includes(text):
        pattern = spec if os.path.isabs(spec) else str(base_dir / spec)
        matches = sorted(glob.glob(pattern))
        if not matches and not glob.has_magic(pattern):
            raise ValueError("include file not found: %s" % pattern)
        for match in matches:
            p = Path(match)
            try:
                rel = str(p.relative_to(base_dir))
            except ValueError:
                rel = str(p)
            if rel in seen:
                continue
            seen.add(rel)
            found.append(rel)
            found.extend(include_closure_from_text(
                p.read_text(encoding="utf-8", errors="replace"), base_dir, seen))
    return sorted(set(found))


def _replace_section_lines(text, section_name, transform):
    lines = text.splitlines(True)
    start = None
    for i, raw in enumerate(lines):
        s = _strip_comment(raw).strip()
        if s.startswith("[") and s.endswith("]"):
            name = s[1:-1].strip()
            if start is not None:
                end = i
                break
            if name.lower() == section_name.lower():
                start = i + 1
    else:
        end = len(lines)
    if start is None:
        return text
    replaced = transform(lines[start:end])
    return "".join(lines[:start] + replaced + lines[end:])


def _apply_output_pin_static_value(text, params):
    section = params["section"]
    value = str(params["value"])
    shutdown = str(params.get("shutdown_value", value))

    def transform(block):
        out = []
        found = False
        has_value = any(re.match(r"^\s*value\s*[:=]", ln) for ln in block)
        has_shutdown = any(re.match(r"^\s*shutdown_value\s*[:=]", ln) for ln in block)
        for raw in block:
            m = re.match(r"^(\s*)static_value\s*[:=]\s*(.*?)(\r?\n)?$", raw)
            if m:
                found = True
                indent, nl = m.group(1), m.group(3) or "\n"
                if not has_value:
                    out.append("%svalue: %s%s" % (indent, value, nl))
                    has_value = True
                if not has_shutdown:
                    out.append("%sshutdown_value: %s%s" % (indent, shutdown, nl))
                    has_shutdown = True
                continue
            out.append(raw)
        return out if found else block

    return _replace_section_lines(text, section, transform)


def _apply_max_accel_to_decel(text, params):
    ratio = str(params["minimum_cruise_ratio"])
    replaced = [False]

    def transform(block):
        out = []
        for raw in block:
            m = re.match(r"^(\s*)max_accel_to_decel\s*[:=].*?(\r?\n)?$", raw)
            if m and not _strip_comment(raw).strip().startswith("#"):
                indent, nl = m.group(1), m.group(2) or "\n"
                out.append("%sminimum_cruise_ratio: %s%s" % (indent, ratio, nl))
                replaced[0] = True
            else:
                out.append(raw)
        return out

    new = _replace_section_lines(text, "printer", transform)
    return new


def _apply_flsun_save_config_alias(text, params):
    return re.sub(r"\bCX_SAVE_CONFIG\b", "SAVE_CONFIG", text)


MIGRATION_FUNCS = {
    "output_pin_static_value": _apply_output_pin_static_value,
    "max_accel_to_decel": _apply_max_accel_to_decel,
    "flsun_save_config_alias": _apply_flsun_save_config_alias,
}


def apply_migrations(text, preset_entry):
    """Apply the manifest-declared schema migrations; preserve all other bytes."""
    applied = []
    current = text
    for mig in preset_entry.get("migrations", []) if preset_entry else []:
        kind = mig.get("kind")
        func = MIGRATION_FUNCS.get(kind)
        if func is None:
            raise ValueError("unknown bootguide migration kind: %r" % (kind,))
        before = current
        current = func(current, mig.get("params") or {})
        if current != before:
            applied.append(kind)
    return current, applied


def slot_dir_from_target(target_path, udisk=DEFAULT_UDISK):
    """Return (slot_number, slot_dir) for a BootGuide printer.cfg target."""
    try:
        target = Path(target_path)
        root = Path(udisk)
        rel = target.relative_to(root)
    except Exception:
        return None, None
    parts = rel.parts
    if len(parts) != 2 or parts[1] != "printer.cfg":
        return None, None
    m = SLOT_RE.match(parts[0])
    if not m:
        return None, None
    slot = 1 if m.group(1) == "" else int(m.group(1))
    if slot < 1 or slot > 4:
        return None, None
    return slot, root / parts[0]


def slot_dir_for(slot, udisk=DEFAULT_UDISK):
    suffix = "" if int(slot) == 1 else str(int(slot))
    return Path(udisk) / ("printer_config" + suffix)


def _read_optional(path):
    try:
        return Path(path).read_bytes()
    except OSError:
        return None


@contextlib.contextmanager
def _compat_lock(state_dir):
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    lock_path = state_dir / "bootguide-compat.lock"
    with open(str(lock_path), "a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def default_validator(config_path, root=DEFAULT_ROOT, udisk=DEFAULT_UDISK,
                      timeout=30.0):
    """Run the pinned Klipper v0.14 config loader in a release-Python subprocess."""
    root = Path(root)
    udisk = Path(udisk)
    current = udisk / "sonicpad/current"
    python = current / "python/bin/python3.12"
    klipper_dir = current / "klipper/klippy"
    script = root / VALIDATOR_REL
    if not python.is_file():
        return {"ok": False, "errors": ["active release Python missing"],
                "warnings": [], "engine": "klipper-v0.14"}
    if not klipper_dir.is_dir():
        return {"ok": False, "errors": ["active release Klipper source missing"],
                "warnings": [], "engine": "klipper-v0.14"}
    if not script.is_file():
        return {"ok": False, "errors": ["Klipper config validator missing"],
                "warnings": [], "engine": "klipper-v0.14"}
    home = tempfile.mkdtemp(prefix="sonicpad-klipper-check-")
    env = os.environ.copy()
    env.update({
        "HOME": home,
        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
        "PYTHONPATH": ":".join([
            str(current / "site/guard"), str(current / "site/klipper"),
            str(current / "site/python-can")]),
        "LD_LIBRARY_PATH": ":".join([str(current / "lib"), "/lib", "/usr/lib"]),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
    })
    try:
        p = subprocess.run(
            [str(python), "-B", str(script), str(config_path),
             "--klipper-dir", str(klipper_dir)],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=timeout, text=True)
    except subprocess.TimeoutExpired:
        shutil.rmtree(home, ignore_errors=True)
        return {"ok": False, "errors": ["Klipper config validation timed out after %.0fs" % timeout],
                "warnings": [], "engine": "klipper-v0.14"}
    except Exception as exc:
        shutil.rmtree(home, ignore_errors=True)
        return {"ok": False, "errors": ["validator launch failed: %s" % exc],
                "warnings": [], "engine": "klipper-v0.14"}
    finally:
        shutil.rmtree(home, ignore_errors=True)
    result = None
    for line in (p.stdout or "").splitlines():
        if line.startswith("RESULT_JSON="):
            try:
                result = json.loads(line[len("RESULT_JSON="):])
            except Exception:
                result = None
    if not isinstance(result, dict):
        return {"ok": False,
                "errors": ["validator produced no result (rc=%s): %s" %
                           (p.returncode, (p.stderr or "")[-800:])],
                "warnings": [], "engine": "klipper-v0.14"}
    out = {
        "ok": bool(result.get("ok")),
        "errors": [] if result.get("ok") else [result.get("error") or result.get("error_type") or "config invalid"],
        "warnings": result.get("warnings") or [],
        "engine": "klipper-v0.14+c9559fa",
    }
    if result.get("error_type"):
        out["error_type"] = result["error_type"]
    return out


def _preset_entry(manifest, preset_name):
    return (manifest.get("presets") or {}).get(preset_name)


def _identify_preset(text, manifest):
    fp = config_fingerprint(text)
    for name, entry in (manifest.get("presets") or {}).items():
        if fp in (entry.get("fingerprint_stock"), entry.get("fingerprint_adapted")):
            return name, entry, fp
    # Fallback for a manifest built before fingerprints were embedded.
    return None, None, fp


def _rollback_ops(ops, backup_dir):
    """Restore target files after a partially applied transaction."""
    for op in reversed(ops):
        target = Path(op["target"])
        if op["existed"]:
            data = (Path(backup_dir) / "files" / op["rel"]).read_bytes()
            atomic_write(target, data, op.get("old_mode"))
        else:
            try:
                if target.exists():
                    target.unlink()
                    fsync_dir(target.parent)
            except OSError:
                pass


def _backup_one(backup_dir, rel, target, existed):
    if existed:
        dest = Path(backup_dir) / "files" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(Path(target).read_bytes())
        return stat.S_IMODE(Path(target).stat().st_mode)
    return None


def reconcile_slot(slot_dir, origin_file=None, manifest=None,
                   manifest_path=None, root=DEFAULT_ROOT, udisk=DEFAULT_UDISK,
                   stock_dir=DEFAULT_STOCK_CONFIG, validator=None,
                   backup_root=None, state_dir=None, allow_blocked=False,
                   apply=True):
    """Install helper closure + migrations and validate one printer slot.

    The operation is serialized, backs up every target it changes, writes via
    atomic replace, validates the assembled config with the real Klipper v0.14
    loader, and rolls back all file changes when validation fails.
    """
    slot_dir = Path(slot_dir)
    printer_cfg = slot_dir / "printer.cfg"
    state_dir = Path(state_dir) if state_dir else Path(udisk) / "sonicpad/state"
    backup_root = Path(backup_root) if backup_root else Path(udisk) / "sonicpad/bootguide-backups"
    if manifest is None:
        manifest = load_manifest(manifest_path, root)
    if validator is None:
        validator = lambda p: default_validator(p, root=root, udisk=udisk)
    result = {
        "schema": "sonicpad-bootguide-slot-result/1",
        "ok": False, "slot_dir": str(slot_dir), "preset": None,
        "compatibility": None, "migrations_applied": [], "helpers": [],
        "changed": [], "preserved": [], "backup_dir": None,
        "validation": None, "errors": [], "blocked": False,
    }
    if not printer_cfg.is_file() or printer_cfg.stat().st_size == 0:
        result["errors"].append("printer.cfg missing or empty: %s" % printer_cfg)
        return result
    try:
        original = printer_cfg.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        result["errors"].append("cannot read printer.cfg: %s" % exc)
        return result
    entry = None
    preset_name = None
    if origin_file:
        candidate = os.path.basename(origin_file)
        if candidate in (manifest.get("presets") or {}):
            preset_name = candidate
            entry = _preset_entry(manifest, preset_name)
    if entry is None:
        preset_name, entry, _fp = _identify_preset(original, manifest)
    result["preset"] = preset_name
    if entry is not None:
        status = entry.get("compatibility")
        result["compatibility"] = status
        reasons = entry.get("reasons") or []
        if status in BLOCKED_COMPATIBILITY and not allow_blocked:
            result["blocked"] = True
            result["errors"].append("; ".join(reasons) or ("preset status is " + str(status)))
            return result
        migrations = entry.get("migrations") or []
        helpers = list(entry.get("helpers") or [])
    else:
        # Custom user config copied through the original UI: preserve it,
        # install any stock helper closure it references, validate as-is.
        result["compatibility"] = "custom"
        migrations = []
        helpers = []
        try:
            incs = include_closure_from_text(original, stock_dir)
        except Exception as exc:
            result["errors"].append("cannot resolve config include closure: %s" % exc)
            return result
        for rel in incs:
            if rel in (manifest.get("helpers") or {}):
                helpers.append(rel)
        helpers = sorted(set(helpers))
    result["helpers"] = helpers
    new_text, applied = apply_migrations(original, entry) if entry else (original, [])
    result["migrations_applied"] = applied
    # Determine operations.
    ops = []
    if new_text != original:
        ops.append({
            "rel": "printer.cfg", "target": str(printer_cfg),
            "data": new_text.encode("utf-8"), "existed": True,
            "old_mode": stat.S_IMODE(printer_cfg.stat().st_mode),
            "action": "migrate",
        })
    helper_defs = manifest.get("helpers") or {}
    known_legacy = manifest.get("known_legacy_helper_sha256") or {}
    for helper in sorted(set(helpers)):
        if helper not in helper_defs:
            result["errors"].append("manifest helper missing: %s" % helper)
            return result
        src = Path(stock_dir) / helper
        if not src.is_file():
            result["errors"].append("stock helper missing: %s" % src)
            return result
        data = src.read_bytes()
        if sha_bytes(data) != helper_defs[helper].get("sha256"):
            result["errors"].append("stock helper hash mismatch: %s" % helper)
            return result
        target = slot_dir / helper
        if target.is_file():
            old = target.read_bytes()
            old_sha = sha_bytes(old)
            if old_sha == sha_bytes(data):
                continue
            if old_sha in (known_legacy.get(helper) or []) or \
                    (helper == "timelapse.cfg" and len(old) == 0):
                action = "upgrade_helper"
            else:
                result["preserved"].append(helper)
                continue
        else:
            old = None
            action = "install_helper"
        ops.append({
            "rel": helper, "target": str(target), "data": data,
            "existed": old is not None,
            "old_mode": stat.S_IMODE(target.stat().st_mode) if old is not None else None,
            "action": action,
        })
    if not ops:
        validation = validator(printer_cfg)
        result["validation"] = validation
        if not validation.get("ok") or validation.get("warnings"):
            result["errors"].append(
                "Klipper v0.14 validation failed: " +
                "; ".join((validation.get("errors") or []) +
                          [str(w) for w in validation.get("warnings") or []]))
            return result
        result["ok"] = True
        _write_slot_state(state_dir, slot_dir, result)
        return result
    # Prepare backup directory + journal.
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    backup_dir = backup_root / ("%s-%s-%d" % (stamp, slot_dir.name, os.getpid()))
    n = 1
    while backup_dir.exists():
        backup_dir = backup_root / ("%s-%s-%d-%d" % (stamp, slot_dir.name, os.getpid(), n))
        n += 1
    backup_dir.mkdir(parents=True)
    for op in ops:
        op["old_mode"] = _backup_one(backup_dir, op["rel"], op["target"],
                                     op["existed"])
    journal = {
        "schema": TRANSACTION_SCHEMA, "status": "in_progress",
        "started_utc": utc_now(), "slot_dir": str(slot_dir),
        "preset": preset_name, "compatibility": result["compatibility"],
        "backup_dir": str(backup_dir),
        "operations": [{"rel": o["rel"], "target": o["target"],
                        "action": o["action"], "existed": o["existed"]} for o in ops],
    }
    write_json(backup_dir / "journal.json", journal)
    result["backup_dir"] = str(backup_dir)
    try:
        for op in ops:
            atomic_write(op["target"], op["data"],
                         op["old_mode"] if op["existed"] else 0o644)
            if op["rel"] != "printer.cfg":
                result["changed"].append(op["rel"])
        validation = validator(printer_cfg)
        result["validation"] = validation
        warnings = validation.get("warnings") or []
        if not validation.get("ok") or warnings:
            errs = list(validation.get("errors") or [])
            errs.extend([str(w) for w in warnings])
            raise ValueError("Klipper v0.14 validation failed: " + "; ".join(errs))
        journal["status"] = "applied"
        journal["finished_utc"] = utc_now()
        journal["validation"] = validation
        write_json(backup_dir / "manifest.json", journal)
        result["ok"] = True
        result["changed"] = [o["rel"] for o in ops]
        _write_slot_state(state_dir, slot_dir, result)
        return result
    except Exception as exc:
        rollback_error = None
        try:
            _rollback_ops(ops, backup_dir)
        except Exception as rexc:
            rollback_error = "%s: %s" % (type(rexc).__name__, rexc)
        journal["status"] = "rolled_back"
        journal["finished_utc"] = utc_now()
        journal["reason"] = "%s: %s" % (type(exc).__name__, exc)
        if rollback_error:
            journal["rollback_error"] = rollback_error
        write_json(backup_dir / "manifest.json", journal)
        result["ok"] = False
        result["errors"].append(str(exc))
        if rollback_error:
            result["errors"].append("rollback error: " + rollback_error)
        result["changed"] = []
        return result


def _write_slot_state(state_dir, slot_dir, result):
    try:
        state_dir = Path(state_dir)
        state_dir.mkdir(parents=True, exist_ok=True)
        write_json(state_dir / ("bootguide-slot-%s.json" % Path(slot_dir).name),
                   {"updated_utc": utc_now(), "result": result})
        write_json(state_dir / "bootguide-compat-last.json",
                   {"updated_utc": utc_now(), "result": result})
    except Exception:
        pass


def reconcile_all(manifest=None, manifest_path=None, root=DEFAULT_ROOT,
                  udisk=DEFAULT_UDISK, stock_dir=DEFAULT_STOCK_CONFIG,
                  validator=None, backup_root=None, state_dir=None):
    """Reconcile every configured slot (1-4); return per-slot outcomes."""
    if manifest is None:
        manifest = load_manifest(manifest_path, root)
    udisk = Path(udisk)
    state_dir = Path(state_dir) if state_dir else udisk / "sonicpad/state"
    results = {}
    with _compat_lock(state_dir):
        for slot in range(1, 5):
            slot_dir = slot_dir_for(slot, udisk)
            cfg = slot_dir / "printer.cfg"
            if not cfg.is_file() or cfg.stat().st_size == 0:
                results[slot] = {"ok": True, "skipped": True,
                                 "reason": "slot not configured", "slot_dir": str(slot_dir)}
                continue
            results[slot] = reconcile_slot(
                slot_dir, manifest=manifest, root=root, udisk=udisk,
                stock_dir=stock_dir, validator=validator,
                backup_root=backup_root, state_dir=state_dir)
        summary = {
            "schema": "sonicpad-bootguide-reconcile-all/1",
            "updated_utc": utc_now(),
            "ok": all(r.get("ok") for r in results.values()),
            "slots": {str(k): v for k, v in results.items()},
        }
        try:
            write_json(state_dir / "bootguide-reconcile-all.json", summary)
        except Exception:
            pass
    return summary


def rollback_transaction(backup_dir):
    backup_dir = Path(backup_dir)
    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema") != TRANSACTION_SCHEMA:
        raise ValueError("not a BootGuide transaction backup")
    if manifest.get("status") != "applied":
        return {"ok": True, "skipped": True,
                "reason": "transaction is not in applied state"}
    for op in manifest.get("operations", []):
        target = Path(op["target"])
        if op["existed"]:
            src = backup_dir / "files" / op["rel"]
            mode = stat.S_IMODE(src.stat().st_mode)
            atomic_write(target, src.read_bytes(), mode)
        else:
            if target.exists():
                target.unlink()
                fsync_dir(target.parent)
    manifest["status"] = "rolled_back_manually"
    manifest["rolled_back_utc"] = utc_now()
    write_json(backup_dir / "manifest.json", manifest)
    return {"ok": True, "backup_dir": str(backup_dir)}


def _json_response_from_django(payload):
    from django.http import JsonResponse
    return JsonResponse(payload)


def snapshot_slot_files(slot_dir):
    """Capture all regular files in one printer slot before vendor copy_file."""
    slot_dir = Path(slot_dir)
    snap = {}
    if not slot_dir.is_dir():
        return snap
    for p in sorted(slot_dir.rglob("*")):
        if p.is_file() and not p.is_symlink():
            rel = str(p.relative_to(slot_dir))
            snap[rel] = {"data": p.read_bytes(),
                         "mode": stat.S_IMODE(p.stat().st_mode)}
    return snap


def restore_slot_files(slot_dir, snapshot):
    """Restore a pre-request slot snapshot and remove files vendor copy added."""
    slot_dir = Path(slot_dir)
    slot_dir.mkdir(parents=True, exist_ok=True)
    for p in sorted(slot_dir.rglob("*"), reverse=True):
        if p.is_file() and not p.is_symlink():
            rel = str(p.relative_to(slot_dir))
            if rel not in snapshot:
                try:
                    p.unlink()
                except OSError:
                    pass
    for rel, rec in snapshot.items():
        atomic_write(slot_dir / rel, rec["data"], rec.get("mode"))


REGISTRY_SNAPSHOT_NAMES = (
    "printer_1.yaml", "printer_2.yaml", "printer_3.yaml", "printer_4.yaml",
    "default_printer.yaml",
    "printer1_stat", "printer2_stat", "printer3_stat", "printer4_stat",
    "printer1_totaltime", "printer2_totaltime", "printer3_totaltime",
    "printer4_totaltime",
)


def snapshot_registry_files(udisk=DEFAULT_UDISK):
    base = Path(udisk) / ".crealityprint"
    return {name: (_read_optional(base / name)) for name in REGISTRY_SNAPSHOT_NAMES}


def restore_registry_files(udisk, snapshot):
    base = Path(udisk) / ".crealityprint"
    base.mkdir(parents=True, exist_ok=True)
    for name, data in snapshot.items():
        p = base / name
        if data is None:
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        else:
            atomic_write(p, data, 0o640)


def snapshot_all_slots(udisk=DEFAULT_UDISK):
    return {slot: snapshot_slot_files(slot_dir_for(slot, udisk))
            for slot in (1, 2, 3, 4)}


def master_snapshot(udisk=DEFAULT_UDISK):
    """Snapshot all four slot configs and native registry files.

    BootGuide's original model list always sends the canonical
    /mnt/UDISK/printer_config/printer.cfg target.  The vendor copy_file handler
    redirects that write to the currently selected printer id
    (default_printer.yaml), and creates printer_N.yaml/status sidecars.  A
    transaction therefore has to cover every slot plus the registry, not only
    the literal target path directory.
    """
    return {
        "slots": snapshot_all_slots(udisk),
        "registry": snapshot_registry_files(udisk),
        "slot_dirs_existed": {slot: slot_dir_for(slot, udisk).is_dir()
                              for slot in (1, 2, 3, 4)},
    }


def restore_master_snapshot(udisk, snapshot):
    for slot in (1, 2, 3, 4):
        slot_dir = slot_dir_for(slot, udisk)
        restore_slot_files(slot_dir, snapshot["slots"].get(slot, {}))
        if not snapshot.get("slot_dirs_existed", {}).get(slot, True):
            try:
                if slot_dir.is_dir() and not any(slot_dir.iterdir()):
                    slot_dir.rmdir()
            except OSError:
                pass
    restore_registry_files(udisk, snapshot.get("registry", {}))


def _default_printer_from_snapshot(snapshot):
    data = (snapshot.get("registry") or {}).get("default_printer.yaml")
    if not data:
        return None
    try:
        for line in data.decode("utf-8", "replace").splitlines():
            m = re.search(r"(\d+)", line)
            if m and 1 <= int(m.group(1)) <= 4:
                return int(m.group(1))
    except Exception:
        pass
    return None


def changed_slots(before, udisk=DEFAULT_UDISK):
    out = []
    for slot in (1, 2, 3, 4):
        if snapshot_slot_files(slot_dir_for(slot, udisk)) != before["slots"].get(slot, {}):
            out.append(slot)
    return out


def changed_registry_slots(before, udisk=DEFAULT_UDISK):
    current = snapshot_registry_files(udisk)
    out = []
    for slot in (1, 2, 3, 4):
        name = "printer_%d.yaml" % slot
        if current.get(name) != (before.get("registry") or {}).get(name):
            out.append(slot)
    return out


def resolve_actual_slot(info, before, udisk=DEFAULT_UDISK, default_before=None):
    """Resolve which slot the vendor actually wrote/registered.

    Canonical model-list target + selected default printer N is the normal
    original UI registration path; explicit printer_configN paths are also
    supported.  Detection compares actual file changes so a vendor redirect
    is never validated against the wrong (usually already healthy) slot.
    """
    if default_before is None:
        default_before = _default_printer_from_snapshot(before)
    dirs = changed_slots(before, udisk)
    regs = changed_registry_slots(before, udisk)
    canonical = bool(info.get("canonical_target"))
    target_slot = int(info.get("slot") or 1)
    if canonical and default_before in (1, 2, 3, 4):
        if default_before in dirs or default_before in regs:
            return default_before, dirs, regs, default_before
    if target_slot in dirs or target_slot in regs:
        return target_slot, dirs, regs, default_before
    if len(dirs) == 1:
        return dirs[0], dirs, regs, default_before
    if len(regs) == 1:
        return regs[0], dirs, regs, default_before
    if canonical and default_before in (1, 2, 3, 4):
        return default_before, dirs, regs, default_before
    return target_slot, dirs, regs, default_before


class SonicPadBootGuideConfigMiddleware(object):
    """Post-copy hook for the original BootGuide ``/files/ copy_file`` call.

    Appended to the vendor Django MIDDLEWARE list.  It only touches
    copy_file requests whose target is one of the four printer.cfg paths; all
    other requests/responses pass through unchanged.  On success the original
    vendor response is returned.  On helper/validation failure a vendor-shaped
    non-0000 JSON error is returned so the original BootGuide UI shows its
    error dialog and does not restart a broken Klipper service.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.root = os.environ.get("SONICPAD_COMPAT_ROOT", DEFAULT_ROOT)
        self.udisk = os.environ.get("SONICPAD_COMPAT_UDISK", DEFAULT_UDISK)
        self.stock_dir = os.environ.get("SONICPAD_COMPAT_STOCK_DIR", DEFAULT_STOCK_CONFIG)
        self.manifest = None
        try:
            self.manifest = load_manifest(root=self.root)
        except Exception:
            self.manifest = None

    def _error_response(self, reason, result=None):
        failure = {
            "code": "4331",
            "msg": "Printer configuration compatibility check failed: " + reason,
            "data": {"reason": reason},
        }
        try:
            return _json_response_from_django(failure)
        except Exception:
            from django.http import HttpResponse
            return HttpResponse(json.dumps(failure), content_type="application/json")

    def _record_middleware_state(self, info, result, extra=None):
        try:
            state_dir = Path(self.udisk) / "sonicpad/state"
            state_dir.mkdir(parents=True, exist_ok=True)
            doc = {"updated_utc": utc_now(), "request": info, "result": result}
            if extra:
                doc.update(extra)
            write_json(state_dir / "bootguide-middleware-last.json", doc)
        except Exception:
            pass

    def _extract_copy_file(self, request):
        try:
            if request.method != "POST" or request.path.rstrip("/") != "/files":
                return None
            raw = request.body
            if not raw:
                return None
            doc = json.loads(raw.decode("utf-8"))
            if not isinstance(doc, dict) or doc.get("method") != "copy_file":
                return None
            params = doc.get("params") or {}
            target = params.get("target_path")
            if not isinstance(target, str):
                return None
            slot, slot_dir = slot_dir_from_target(target, self.udisk)
            if slot is None:
                return None
            canonical = os.path.realpath(target) == os.path.realpath(
                str(Path(self.udisk) / "printer_config" / "printer.cfg"))
            return {
                "slot": slot, "slot_dir": str(slot_dir),
                "canonical_target": canonical,
                "origin_file": params.get("origin_file"),
                "target_path": target,
            }
        except Exception:
            return None

    def __call__(self, request):
        info = self._extract_copy_file(request)
        if not info:
            return self.get_response(request)
        # Known unsupported/laser/test presets fail before the vendor writes a
        # single byte, so a failed selection cannot destroy a healthy slot.
        if self.manifest is None:
            try:
                self.manifest = load_manifest(root=self.root)
            except Exception:
                self.manifest = None
        origin = info.get("origin_file")
        if origin and self.manifest is not None:
            entry = (self.manifest.get("presets") or {}).get(os.path.basename(origin))
            if entry and entry.get("compatibility") in BLOCKED_COMPATIBILITY:
                reason = "; ".join(entry.get("reasons") or [
                    "preset compatibility status is " + str(entry.get("compatibility"))])
                result = {"ok": False, "blocked": True,
                          "compatibility": entry.get("compatibility"),
                          "errors": [reason]}
                self._record_middleware_state(info, result, {"vendor_called": False})
                return self._error_response(reason, result)
        # Snapshot every slot AND the native registry before the vendor
        # implementation writes. Original model registration sends the
        # canonical printer_config/printer.cfg target and the vendor redirects
        # it to the currently selected printer id, creating printer_N.yaml and
        # status sidecars outside the target directory. A failure/validation
        # rollback must restore all of that.
        snapshot = master_snapshot(self.udisk)
        default_before = _default_printer_from_snapshot(snapshot)
        vendor_called = False
        try:
            vendor_called = True
            response = self.get_response(request)
            body = response.content.decode("utf-8")
            payload = json.loads(body)
        except Exception:
            try:
                restore_master_snapshot(self.udisk, snapshot)
            except Exception:
                pass
            return self._error_response("BootGuide copy response could not be parsed; slot and registry restored")
        if not isinstance(payload, dict) or str(payload.get("code")) != "0000":
            # Vendor view reported failure after possibly writing partial
            # files; restore the exact pre-request slot and registry state.
            try:
                restore_master_snapshot(self.udisk, snapshot)
            except Exception:
                pass
            info_out = dict(info, vendor_called=vendor_called)
            self._record_middleware_state(info_out, {"ok": False, "vendor_code": payload.get("code")},
                                          {"vendor_called": vendor_called, "vendor_rollback": True})
            return response
        actual_slot, dirs_changed, regs_changed, default_before = resolve_actual_slot(
            info, snapshot, self.udisk, default_before)
        slot_dir = slot_dir_for(actual_slot, self.udisk)
        info_exec = dict(info)
        info_exec.update({
            "requested_slot": info["slot"], "slot": actual_slot,
            "slot_dir": str(slot_dir),
            "canonical_target": bool(info.get("canonical_target")),
            "default_printer_before": default_before,
            "changed_slots": dirs_changed,
            "changed_registry_slots": regs_changed,
        })
        try:
            result = reconcile_slot(
                slot_dir, origin_file=info["origin_file"],
                manifest=self.manifest, root=self.root, udisk=self.udisk,
                stock_dir=self.stock_dir)
        except Exception as exc:
            result = {"ok": False, "errors": ["%s: %s" % (type(exc).__name__, exc)]}
        if result.get("ok"):
            self._record_middleware_state(info_exec, result, {"vendor_called": True})
            return response
        # Validation/transaction failure: reconcile_slot already rolled back
        # its own helper/migration changes; now restore the vendor's overwrite
        # of all slots and registry sidecars to pre-request state.
        try:
            restore_master_snapshot(self.udisk, snapshot)
            result = dict(result)
            result["vendor_rollback"] = True
        except Exception as exc:
            result = dict(result)
            result["errors"] = list(result.get("errors") or []) + [
                "vendor rollback failed: %s: %s" % (type(exc).__name__, exc)]
        reason = "; ".join(result.get("errors") or ["printer configuration compatibility check failed"])
        self._record_middleware_state(info_exec, result, {"vendor_called": True})
        return self._error_response(reason, result)


def _print_result(obj):
    print(json.dumps(obj, indent=2, sort_keys=True))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--udisk", default=DEFAULT_UDISK)
    ap.add_argument("--stock-dir", default=DEFAULT_STOCK_CONFIG)
    ap.add_argument("--manifest", default=None)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("reconcile-slot")
    p.add_argument("--slot-dir", required=True)
    p.add_argument("--origin-file", default=None)
    p.add_argument("--allow-blocked", action="store_true")
    p = sub.add_parser("reconcile-all")
    p = sub.add_parser("rollback")
    p.add_argument("--backup-dir", required=True)
    p = sub.add_parser("identify")
    p.add_argument("--config", required=True)
    args = ap.parse_args(argv)
    if args.command == "reconcile-slot":
        result = reconcile_slot(
            args.slot_dir, origin_file=args.origin_file,
            manifest_path=args.manifest, root=args.root, udisk=args.udisk,
            stock_dir=args.stock_dir, allow_blocked=args.allow_blocked)
        _print_result(result)
        return 0 if result.get("ok") else 1
    if args.command == "reconcile-all":
        result = reconcile_all(manifest_path=args.manifest, root=args.root,
                               udisk=args.udisk, stock_dir=args.stock_dir)
        _print_result(result)
        return 0 if result.get("ok") else 1
    if args.command == "rollback":
        result = rollback_transaction(args.backup_dir)
        _print_result(result)
        return 0 if result.get("ok") else 1
    if args.command == "identify":
        manifest = load_manifest(args.manifest, args.root)
        text = Path(args.config).read_text(encoding="utf-8", errors="replace")
        name, entry, fp = _identify_preset(text, manifest)
        _print_result({"preset": name, "compatibility": entry and entry.get("compatibility"),
                       "fingerprint": fp})
        return 0 if name else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
