#!/usr/bin/env python3
"""Phase 3M.1 transactional Creality Klipper compatibility for pinned v0.14.

Safety-review rewrite.  The release Klipper tree is never edited; a
sitecustomize import hook patches only the runtime classes in memory.

Restored features:

* Power-loss checkpoints and recovery, **gated by an explicit root-owned
  qualification policy** (missing/disabled policy means no automatic recovery).
  A checkpoint is a transaction: two stock-facing files plus an integrity
  manifest with full file/config/generation/executed-state identity.  It is
  captured only on the reactor thread at a complete-command boundary after the
  motion queue has drained.  Recovery validates every identity and uses real
  G28 homing + policy-defined safe Z clearance; it never fabricates homing
  state.  Any failure aborts the job without executing file G-code, turns
  heaters off, reports a print_stats error, preserves bounded evidence and
  requires an explicit new start.
* Conditional stock M600 / SWAP_RESUME commands.  They are registered only at
  klippy:connect if no user command with that name exists, so user macros are
  never overwritten.  The original Fluidd-pad material-break dialog actually
  uses Moonraker printer.print.pause/resume -> PAUSE/RESUME macros (its
  addConsoleEntry("M600"/"SWAP_RESUME") calls only write console display
  text); PAUSE/RESUME and their preset macros remain untouched and are tested.
* Runtime capability status for the health supervisor.  A per-slot status
  file reports loaded patches, command registration/conflicts and errors so a
  partial compatibility load cannot pass a release trial.  Old-runtime
  fallback skips this requirement via the rootfs marker/runtime check.
"""
import hashlib
import glob
import json
import logging
import math
import os
import re
import shutil
import stat
import sys
import time
import uuid
from pathlib import Path

CHECKPOINT_SCHEMA = "sonicpad-phase3m-checkpoint/1"
POLICY_SCHEMA = "sonicpad-power-loss-recovery-policy/1"
STATUS_SCHEMA = "sonicpad-klipper-compat-status/1"
POLICY_FILENAME = "power-loss-recovery-policy.json"
MAX_CHECKPOINT_FILE_BYTES = 4 * 1024 * 1024 * 1024
MAX_EVIDENCE_DIRS = 5
DEFAULT_CHECKPOINT_INTERVAL_S = 1.0
MAX_CONFIG_FILES = 128
MAX_CONFIG_FILE_BYTES = 4 * 1024 * 1024
MAX_CONFIG_TOTAL_BYTES = 16 * 1024 * 1024
_PATCH_MARK = "_phase3m_patched"


class RecoveryError(Exception):
    """A recovery must be aborted; no file G-code may run."""


class CheckpointDeferred(Exception):
    """No safe checkpoint can be taken at this instant (queue not drained)."""


def _udisk():
    return Path(os.environ.get("SONICPAD_UDISK", "/mnt/UDISK"))


def _creality_dir():
    return _udisk() / ".crealityprint"


def _state_dir():
    return _udisk() / "sonicpad" / "state"


def _utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _finite(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _atomic_write_bytes(path, data, mode=0o640):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".phase3m-tmp.%d.%s" % (
        os.getpid(), uuid.uuid4().hex))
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


def _write_json(path, doc, mode=0o640):
    _atomic_write_bytes(path, (json.dumps(doc, indent=2, sort_keys=True) +
                               "\n").encode("utf-8"), mode)


def _read_json(path, max_bytes=1024 * 1024):
    try:
        p = Path(path)
        st = p.stat()
        if not stat.S_ISREG(st.st_mode) or st.st_size > max_bytes:
            return None, "not a regular/limited-size JSON file"
        return json.loads(p.read_text(encoding="utf-8")), None
    except Exception as exc:
        return None, "%s: %s" % (type(exc).__name__, exc)


def print_switch_enabled():
    try:
        doc = json.loads((_creality_dir() / "print_switch.txt").read_text(
            encoding="utf-8", errors="replace"))
        return bool(isinstance(doc, dict) and doc.get("switch") is True)
    except Exception:
        return False


def mcu_serial_name(printer):
    try:
        mcu = printer.lookup_object("mcu", None)
        serial = getattr(mcu, "_serial", None)
        dev = getattr(serial, "serial_dev", None)
        port = getattr(dev, "port", None)
        if not port:
            return None
        name = str(port).rstrip("/").split("/")[-1]
        if not name or "/" in name or name in (".", ".."):
            return None
        return name
    except Exception:
        return None


def save_paths(printer):
    name = mcu_serial_name(printer)
    if not name:
        return None
    base = _udisk()
    return {
        "serial": name,
        "coord": base / (name + "_gcode_coordinate.save"),
        "file": base / (name + "_print_file_name.save"),
        "manifest": base / (name + "_phase3m_checkpoint.json"),
    }


# ---------------------------------------------------------------------------
# Qualification policy and printer/config identity
# ---------------------------------------------------------------------------
def _load_policy():
    """Return (policy, policy_sha256, reason). Missing policy = disabled."""
    path = _state_dir() / POLICY_FILENAME
    if not path.is_file():
        return None, None, "power-loss recovery policy missing (disabled by default)"
    try:
        st = path.stat()
        if not stat.S_ISREG(st.st_mode):
            raise RecoveryError("policy is not a regular file")
        if st.st_mode & 0o022:
            raise RecoveryError("policy is group/world writable")
        if st.st_size > 65536:
            raise RecoveryError("policy too large")
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        doc = json.loads(raw.decode("utf-8"))
        if not isinstance(doc, dict) or doc.get("schema") != POLICY_SCHEMA:
            raise RecoveryError("unexpected policy schema")
        if doc.get("enabled") is not True:
            return None, digest, "power-loss recovery policy disabled"
        models = doc.get("models")
        if not isinstance(models, list) or not models:
            raise RecoveryError("policy has no qualified models")
        return doc, digest, None
    except Exception as exc:
        return None, None, "invalid power-loss recovery policy: %s" % exc


def _select_policy(policy, identity):
    if policy is None:
        raise RecoveryError("power-loss recovery disabled by policy")
    if identity.get("is_laser"):
        raise RecoveryError("laser configurations are not qualified for recovery")
    if identity.get("kinematics") != "cartesian":
        raise RecoveryError("kinematics %r is not qualified for recovery" % (
            identity.get("kinematics"),))
    for entry in policy.get("models", []):
        if not isinstance(entry, dict):
            continue
        if entry.get("model") != identity.get("model"):
            continue
        if entry.get("kinematics") != "cartesian":
            continue
        safe_z = _finite(entry.get("safe_z_mm"))
        clearance = _finite(entry.get("clearance_mm"))
        retract = _finite(entry.get("resume_retract_mm", 0.2))
        interval = _finite(entry.get("checkpoint_interval_s",
                                    DEFAULT_CHECKPOINT_INTERVAL_S))
        if safe_z is None or clearance is None or clearance < 0:
            raise RecoveryError("qualified model policy has invalid safe_z/clearance")
        if retract is None or retract < 0 or retract > 2:
            raise RecoveryError("qualified model policy has invalid resume_retract_mm")
        if interval is None or interval < 0.25 or interval > 30:
            raise RecoveryError("qualified model policy has invalid checkpoint interval")
        return {
            "model": entry["model"], "kinematics": "cartesian",
            "safe_z_mm": safe_z, "clearance_mm": clearance,
            "resume_retract_mm": retract,
            "checkpoint_interval_s": interval,
        }
    raise RecoveryError("no qualified power-loss recovery profile for model %r" % (
        identity.get("model"),))


def _config_comment_stripped(line):
    pos = line.find("#")
    return line[:pos] if pos >= 0 else line


def _config_header(line):
    stripped = line.strip()
    if len(stripped) >= 2 and stripped.startswith("[") and stripped.endswith("]"):
        return stripped[1:-1].strip()
    return None


def _read_config_identity(printer):
    """Hash the full include closure, not only the top-level printer.cfg.

    Included macros, safe_z_home/homing_override, bed_mesh, probe and geometry
    files change recovery behavior.  A checkpoint must be rejected if any
    file in the configuration closure changes, disappears, or is reordered.
    """
    try:
        args = printer.get_start_args() or {}
    except Exception:
        args = {}
    cfg = args.get("config_file") or args.get("config") or args.get("printer_cfg")
    if not cfg:
        raise RecoveryError("printer config_file start argument unavailable")
    path = Path(cfg)
    try:
        if not path.is_file():
            raise RecoveryError("printer config file unavailable: %s" % cfg)
        raw = path.read_bytes()
    except OSError as exc:
        raise RecoveryError("cannot read printer config: %s" % exc)
    real = os.path.realpath(str(path))
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()
    model = "unknown"
    for line in lines[:20]:
        m = re.match(r"^\s*#\s*!\s*(.+?)\s*$", line)
        if m:
            model = m.group(1).strip()
            break
    closure = []
    total_bytes = 0
    values = {"kinematics": [], "mcu_serial": []}

    def _scan(filename, chain):
        nonlocal total_bytes
        filename = os.path.abspath(filename)
        file_real = os.path.realpath(filename)
        if file_real in chain:
            raise RecoveryError("recursive config include: %s" % filename)
        if len(closure) >= MAX_CONFIG_FILES:
            raise RecoveryError("config include closure exceeds %d files" %
                                MAX_CONFIG_FILES)
        try:
            st = os.stat(file_real)
            if not stat.S_ISREG(st.st_mode):
                raise RecoveryError("config include is not a regular file: %s" %
                                    file_real)
            if st.st_size > MAX_CONFIG_FILE_BYTES:
                raise RecoveryError("config include too large: %s" % file_real)
            file_raw = Path(file_real).read_bytes()
        except OSError as exc:
            raise RecoveryError("cannot read config include %s: %s" %
                                (file_real, exc))
        if len(file_raw) != st.st_size:
            raise RecoveryError("config changed while reading: %s" % file_real)
        total_bytes += len(file_raw)
        if total_bytes > MAX_CONFIG_TOTAL_BYTES:
            raise RecoveryError("config include closure exceeds %d bytes" %
                                MAX_CONFIG_TOTAL_BYTES)
        closure.append({
            "path": file_real,
            "bytes": len(file_raw),
            "sha256": hashlib.sha256(file_raw).hexdigest(),
        })
        file_text = file_raw.decode("utf-8", errors="replace")
        current = None
        for raw_line in file_text.split("\n"):
            line = _config_comment_stripped(raw_line)
            header = _config_header(line)
            if header is not None:
                if header.startswith("include "):
                    spec = header[8:].strip()
                    if not spec:
                        raise RecoveryError("empty config include in %s" % file_real)
                    pattern = spec if os.path.isabs(spec) else os.path.join(
                        os.path.dirname(filename), spec)
                    matches = sorted(glob.glob(pattern))
                    if not matches and not glob.has_magic(pattern):
                        raise RecoveryError("config include does not exist: %s" %
                                            pattern)
                    for match in matches:
                        _scan(match, chain + [file_real])
                    continue
                current = header.lower()
                continue
            if current is None:
                continue
            stripped = line.strip()
            if not stripped or stripped.startswith(("{", "[")):
                continue
            m = re.match(r"^([A-Za-z0-9_]+)\s*[:=]\s*(.*)$", stripped)
            if not m:
                continue
            key, value = m.group(1).strip().lower(), m.group(2).strip().strip('"\'')
            if current == "printer" and key == "kinematics":
                values["kinematics"].append(value.lower())
            elif current == "mcu" and key == "serial":
                values["mcu_serial"].append(value)

    _scan(str(path), [])
    if not closure or closure[0]["sha256"] != hashlib.sha256(raw).hexdigest():
        raise RecoveryError("printer config changed during identity scan")
    unique = {}
    for name, found in values.items():
        nonempty = [v for v in found if v]
        if len(set(nonempty)) > 1:
            raise RecoveryError("conflicting %s values in config closure: %r" %
                                (name, sorted(set(nonempty))))
        unique[name] = nonempty[0] if nonempty else ""
    closure_hash = hashlib.sha256()
    for entry in closure:
        closure_hash.update(("%s\0%s\n" % (entry["path"], entry["sha256"])).encode(
            "utf-8", "surrogateescape"))
    kinematics = unique["kinematics"] or "unknown"
    mcu_serial = unique["mcu_serial"]
    is_laser = ("laser" in model.lower()) or (lines and "laser" in lines[0].lower())
    return {
        "path": real,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "model": model,
        "kinematics": kinematics,
        "mcu_serial": mcu_serial,
        "is_laser": bool(is_laser),
        "closure_sha256": closure_hash.hexdigest(),
    }


def _printer_identity(printer):
    config = _read_config_identity(printer)
    serial = mcu_serial_name(printer)
    if not serial:
        raise RecoveryError("MCU serial port name unavailable")
    slot = None
    m = re.search(r"usb_serial_(\d+)$", serial)
    if m:
        slot = int(m.group(1))
    if slot is None:
        m = re.search(r"printer_config(\d*)", config["path"])
        if m:
            slot = int(m.group(1) or "1")
    if slot is None or slot < 1 or slot > 4:
        raise RecoveryError("cannot determine printer slot from %r" % serial)
    config["serial"] = serial
    config["slot"] = slot
    return config


def _file_hash(path, expected_stat=None):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise RecoveryError("checkpoint file is not a regular file")
        if st.st_size > MAX_CHECKPOINT_FILE_BYTES:
            raise RecoveryError("print file too large for checkpoint validation")
        while True:
            block = f.read(1 << 20)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def _capture_file_identity(vsd):
    cf = getattr(vsd, "current_file", None)
    if cf is None:
        raise RecoveryError("no current print file")
    try:
        fdst = os.fstat(cf.fileno())
        path = os.path.realpath(cf.name)
        st = os.stat(path)
    except Exception as exc:
        raise RecoveryError("cannot stat current print file: %s" % exc)
    if (fdst.st_dev, fdst.st_ino, fdst.st_size, fdst.st_mtime_ns) != (
            st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns):
        raise RecoveryError("print file identity changed before checkpoint")
    if not stat.S_ISREG(st.st_mode):
        raise RecoveryError("print file is not a regular file")
    if st.st_size > MAX_CHECKPOINT_FILE_BYTES:
        raise RecoveryError("print file exceeds checkpoint size bound")
    stat_key = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    cache = getattr(vsd, "_phase3m_hash_cache", None)
    digest = None
    if isinstance(cache, dict) and cache.get("path") == path and \
            cache.get("key") == stat_key and \
            isinstance(cache.get("sha256"), str) and len(cache["sha256"]) == 64:
        # The layout file is immutable during a print.  Reuse the full SHA-256
        # only while dev/ino/size/mtime_ns are unchanged; any replacement or
        # edit invalidates the cache and forces a fresh full hash.  This keeps
        # checkpointing from re-reading a large print file every interval on
        # the reactor thread.
        digest = cache["sha256"]
    else:
        digest = _file_hash(path)
        try:
            st2 = os.stat(path)
        except OSError as exc:
            raise RecoveryError("print file vanished during hashing: %s" % exc)
        if (st2.st_dev, st2.st_ino, st2.st_size, st2.st_mtime_ns) != stat_key:
            raise RecoveryError("print file changed while checkpoint was hashing")
        vsd._phase3m_hash_cache = {
            "path": path, "key": stat_key, "sha256": digest}
    return {
        "path": path,
        "canonical_path": "/root/gcode_files/" + os.path.basename(path),
        "dev": int(st.st_dev), "ino": int(st.st_ino),
        "size": int(st.st_size), "mtime_ns": int(st.st_mtime_ns),
        "sha256": digest,
    }


def _verify_file_identity(identity, current_file):
    if not isinstance(identity, dict) or not isinstance(current_file, object):
        return "checkpoint file identity missing"
    try:
        path = os.path.realpath(current_file.name)
        st = os.stat(path)
        fdst = os.fstat(current_file.fileno())
    except Exception as exc:
        return "cannot stat current print file: %s" % exc
    if path != identity.get("path"):
        return "print file path/name changed"
    if (int(st.st_dev), int(st.st_ino), int(st.st_size),
            int(st.st_mtime_ns)) != (
            identity.get("dev"), identity.get("ino"), identity.get("size"),
            identity.get("mtime_ns")):
        return "print file replaced or modified (stat identity mismatch)"
    if (fdst.st_dev, fdst.st_ino, fdst.st_size, fdst.st_mtime_ns) != (
            st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns):
        return "print file descriptor and path differ"
    if int(st.st_size) > MAX_CHECKPOINT_FILE_BYTES:
        return "print file too large for validation"
    try:
        digest = _file_hash(path)
    except Exception as exc:
        return "cannot hash current print file: %s" % exc
    if digest != identity.get("sha256"):
        return "print file content changed (sha256 mismatch)"
    return None


def _byte_at_is_newline(path, pos):
    try:
        with open(str(path), "rb") as f:
            f.seek(pos - 1)
            return f.read(1) == b"\n"
    except Exception:
        return False


def _scan_fan_state(file_path, file_position, window=65536):
    try:
        with open(str(file_path), "rb") as f:
            size = f.seek(0, os.SEEK_END)
            pos = max(0, min(int(file_position), size))
            f.seek(max(0, pos - window))
            data = f.read(pos - max(0, pos - window))
        text = data.decode("utf-8", errors="replace")
    except Exception:
        return ""
    last = ""
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("M106") or line.startswith("M107"):
            if re.match(r"^M10[67](?:\s+S\d+)?$", line):
                last = line
    return last


def _heater_snapshot(printer, toolhead_status):
    heaters = printer.lookup_object("heaters", None)
    table = getattr(heaters, "heaters", None)
    if not isinstance(table, dict):
        raise RecoveryError("validated heater objects unavailable")
    active = toolhead_status.get("extruder")
    if active != "extruder":
        raise RecoveryError("unsupported/multi-tool active extruder %r" % (active,))
    if set(table.keys()) != {"extruder", "heater_bed"}:
        raise RecoveryError("unexpected heater set: %r" % sorted(table.keys()))
    out = {}
    for name in ("extruder", "heater_bed"):
        h = table.get(name)
        mn = _finite(getattr(h, "min_temp", None))
        mx = _finite(getattr(h, "max_temp", None))
        target = _finite(getattr(h, "target_temp", None))
        if mn is None or mx is None or target is None or mx <= mn:
            raise RecoveryError("unknown heater limits for %s" % name)
        if target < 0 or target > mx or (target != 0 and target < mn):
            raise RecoveryError("heater %s target outside validated limits" % name)
        out[name] = {"min_temp": mn, "max_temp": mx, "target": target}
    return out


def _transform_state(gcode_move):
    transform = getattr(gcode_move, "move_transform", None)
    if transform is None:
        return "none"
    if type(transform).__name__ == "BedMesh":
        try:
            if getattr(transform, "z_mesh", None) is None:
                return "bed_mesh_inactive"
        except Exception:
            pass
        raise RecoveryError("active bed mesh transform is not qualified")
    raise RecoveryError("unsupported coordinate transform %s" % type(transform).__name__)


def _limits_from_status(status):
    amin = status.get("axis_minimum")
    amax = status.get("axis_maximum")
    try:
        amin = [float(x) for x in list(amin)[:3]]
        amax = [float(x) for x in list(amax)[:3]]
    except Exception:
        raise RecoveryError("printer axis limits unavailable")
    if len(amin) != 3 or len(amax) != 3:
        raise RecoveryError("printer axis limits incomplete")
    for i in range(3):
        if _finite(amin[i]) is None or _finite(amax[i]) is None or amax[i] <= amin[i]:
            raise RecoveryError("invalid printer axis limits")
    return amin, amax


def _checkpoint_paths_or_none(vsd):
    return save_paths(vsd.printer)


def _checkpoint_requested(vsd):
    if not print_switch_enabled():
        return False, "print_switch disabled"
    paths = save_paths(vsd.printer)
    if not paths:
        return False, "MCU serial unavailable"
    if any(paths[k].exists() for k in ("coord", "file", "manifest")):
        return True, "checkpoint artifacts present"
    return False, "no checkpoint artifacts"


def _capture_checkpoint(vsd, eventtime):
    """Capture an executed-state snapshot; None/Deferred means do not save."""
    policy, policy_sha, policy_reason = _load_policy()
    if policy is None:
        return None
    identity = _printer_identity(vsd.printer)
    entry = _select_policy(policy, identity)
    printer = vsd.printer
    toolhead = printer.lookup_object("toolhead", None)
    gcode_move = printer.lookup_object("gcode_move", None)
    mcu = printer.lookup_object("mcu", None)
    if toolhead is None or gcode_move is None or mcu is None:
        raise CheckpointDeferred("required Klipper objects unavailable")
    try:
        ts = toolhead.get_status(eventtime)
        tpos = list(ts.get("position") or toolhead.get_position())
    except Exception as exc:
        raise CheckpointDeferred("toolhead status unavailable: %s" % exc)
    homed = str(ts.get("homed_axes") or "")
    if not all(a in homed for a in "xyz"):
        raise CheckpointDeferred("axes not homed; no executed-state proof")
    amin, amax = _limits_from_status(ts)
    if ts.get("extra_axes") not in ({}, {"extruder": 3}):
        raise RecoveryError("extra axes/multi-tool are not qualified")
    if getattr(gcode_move, "axis_map", None) != {
            "X": 0, "Y": 1, "Z": 2, "E": 3}:
        raise RecoveryError("non-standard G-code axis map")
    try:
        print_time = _finite(getattr(toolhead, "print_time"))
        est_time = _finite(mcu.estimated_print_time(eventtime))
    except Exception:
        print_time = est_time = None
    if print_time is None or est_time is None:
        raise CheckpointDeferred("cannot verify executed motion queue")
    if print_time - est_time > 0.02:
        raise CheckpointDeferred("motion queue not fully executed")
    last = [_finite(x) for x in list(getattr(gcode_move, "last_position", []))]
    if len(last) != 4 or any(x is None for x in last):
        raise RecoveryError("G-code position state invalid")
    if any(abs(float(tpos[i]) - last[i]) > 0.02 for i in range(4)):
        raise CheckpointDeferred("G-code state and executed toolhead position differ")
    for i in range(3):
        if not (amin[i] - 0.001 <= last[i] <= amax[i] + 0.001):
            raise RecoveryError("saved position outside validated axis limits")
    transform_state = _transform_state(gcode_move)
    heaters = _heater_snapshot(printer, ts)
    if not (amin[2] <= entry["safe_z_mm"] <= amax[2]):
        raise RecoveryError("qualified safe_z is outside printer Z limits")
    if last[2] + entry["clearance_mm"] > entry["safe_z_mm"]:
        raise RecoveryError(
            "qualified safe_z does not clear current Z by clearance_mm")
    base = [_finite(x) for x in list(gcode_move.base_position)]
    homing = [_finite(x) for x in list(gcode_move.homing_position)]
    if len(base) < 4 or len(homing) < 3 or any(x is None for x in base[:4]) or \
            any(x is None for x in homing[:3]):
        raise RecoveryError("G-code coordinate offsets invalid")
    speed_factor = _finite(getattr(gcode_move, "speed_factor", None))
    extrude_factor = _finite(getattr(gcode_move, "extrude_factor", None))
    speed = _finite(getattr(gcode_move, "speed", None))
    if not speed_factor or speed_factor <= 0 or not extrude_factor or \
            extrude_factor <= 0 or not speed or speed <= 0:
        raise RecoveryError("G-code speed/extrusion factors invalid")
    file_identity = _capture_file_identity(vsd)
    pos = int(getattr(vsd, "file_position", 0) or 0)
    size = int(file_identity["size"])
    if pos <= 0 or pos >= size:
        raise CheckpointDeferred("no complete executed command boundary yet")
    if not _byte_at_is_newline(file_identity["path"], pos):
        raise RecoveryError("checkpoint position is not a complete-command boundary")
    ps = getattr(vsd, "print_stats", None)
    filament_used = _finite(getattr(ps, "filament_used", 0)) or 0.0
    duration = _finite(getattr(ps, "print_duration", 0)) or 0.0
    return {
        "kind": "checkpoint-snapshot",
        "identity": identity,
        "policy": entry,
        "policy_sha256": policy_sha,
        "file": file_identity,
        "file_position": pos,
        "completed_commands": int(getattr(vsd, "_phase3m_completed_lines", 0)),
        "gcode": {
            "last_position": last,
            "base_position": base[:4],
            "homing_position": homing[:3] + [0.0],
            "absolute_coord": bool(getattr(gcode_move, "absolute_coord", True)),
            "absolute_extrude": bool(getattr(gcode_move, "allow_absolute_extrude", True)),
            "speed": speed, "speed_factor": speed_factor,
            "extrude_factor": extrude_factor,
        },
        "limits": {"minimum": amin, "maximum": amax},
        "homed_axes": homed,
        "active_extruder": "extruder",
        "heaters": heaters,
        "transform_state": transform_state,
        "fan_state": _scan_fan_state(file_identity["path"], pos),
        "filament_used": filament_used,
        "last_print_duration": duration,
    }


def _write_checkpoint(vsd, snapshot):
    paths = save_paths(vsd.printer)
    if not paths:
        raise RecoveryError("MCU serial unavailable for checkpoint")
    generation = int(getattr(vsd, "_phase3m_generation", 0)) + 1
    coord_doc = {"file_position": int(snapshot["file_position"]),
                 "base_position_e": round(snapshot["gcode"]["base_position"][3], 3)}
    coord_text = json.dumps(coord_doc, sort_keys=True)
    coord_bytes = (coord_text + "\n" + coord_text + "\n").encode("utf-8")
    g = snapshot["gcode"]
    file_doc = {
        "file_path": snapshot["file"]["canonical_path"],
        "absolute_coord": g["absolute_coord"],
        "absolute_extrude": g["absolute_extrude"],
        "speed_factor": g["speed_factor"], "extrude_factor": g["extrude_factor"],
        "fan_state": snapshot["fan_state"],
        "filament_used": snapshot["filament_used"],
        "last_print_duration": snapshot["last_print_duration"],
    }
    file_bytes = (json.dumps(file_doc, sort_keys=True) + "\n").encode("utf-8")
    manifest = {
        "schema": CHECKPOINT_SCHEMA,
        "generation": generation,
        "pair_id": uuid.uuid4().hex,
        "created_utc": _utc_now(),
        "serial": snapshot["identity"]["serial"],
        "slot": snapshot["identity"]["slot"],
        "config": {k: snapshot["identity"][k] for k in
                   ("path", "sha256", "model", "kinematics", "mcu_serial",
                         "is_laser", "closure_sha256")},
        "policy_sha256": snapshot["policy_sha256"],
        "policy": {k: snapshot["policy"][k] for k in
                   ("safe_z_mm", "clearance_mm", "resume_retract_mm")},
        "file": snapshot["file"],
        "file_position": int(snapshot["file_position"]),
        "completed_commands": snapshot["completed_commands"],
        "gcode": g,
        "limits": snapshot["limits"],
        "homed_axes": snapshot["homed_axes"],
        "active_extruder": snapshot["active_extruder"],
        "heaters": snapshot["heaters"],
        "transform_state": snapshot["transform_state"],
        "fan_state": snapshot["fan_state"],
        "stock_sha256": {
            "coordinate": hashlib.sha256(coord_bytes).hexdigest(),
            "print_file": hashlib.sha256(file_bytes).hexdigest(),
        },
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) +
                      "\n").encode("utf-8")
    directory = paths["coord"].parent
    directory.mkdir(parents=True, exist_ok=True)
    tmp = {}
    try:
        for key, data in (("coord", coord_bytes), ("file", file_bytes),
                          ("manifest", manifest_bytes)):
            t = directory / ("." + paths[key].name + ".phase3m-tmp.%d.%s" % (
                os.getpid(), uuid.uuid4().hex))
            with open(str(t), "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(str(t), 0o640)
            tmp[key] = t
        # Commit order: stock pair first, integrity manifest last.  Any power
        # loss before the manifest rename leaves a torn/invalid pair that
        # validation rejects; a manifest never describes files not yet present.
        os.replace(str(tmp["coord"]), str(paths["coord"]))
        os.replace(str(tmp["file"]), str(paths["file"]))
        os.replace(str(tmp["manifest"]), str(paths["manifest"]))
        tmp.clear()
    finally:
        for t in tmp.values():
            try:
                t.unlink()
            except OSError:
                pass
    vsd._phase3m_generation = generation
    vsd._phase3m_last_checkpoint_utc = manifest["created_utc"]
    return manifest


def _clear_active_checkpoint(vsd):
    """Remove active artifacts; return True only when none remain."""
    paths = save_paths(vsd.printer)
    if not paths:
        return True
    for key in ("manifest", "coord", "file"):
        try:
            paths[key].unlink()
        except OSError:
            pass
    return not any(paths[k].exists() for k in ("manifest", "coord", "file"))


def _quarantine_checkpoint(vsd, stage, reason, detail=None):
    """Preserve bounded evidence, then remove active artifacts."""
    paths = save_paths(vsd.printer)
    if not paths:
        return None
    base = _state_dir() / "power-loss-recovery-failures"
    serial = paths["serial"]
    name = "%s-%s-%d-%s" % (_utc_now().replace(":", "").replace("-", ""),
                            re.sub(r"[^A-Za-z0-9_.-]", "_", serial), os.getpid(),
                            uuid.uuid4().hex[:8])
    target = base / name
    try:
        base.mkdir(parents=True, exist_ok=True)
        target.mkdir(mode=0o700, exist_ok=False)
        for key in ("coord", "file", "manifest"):
            src = paths[key]
            if src.is_file():
                shutil.copy2(str(src), str(target / src.name))
        _write_json(target / "failure.json", {
            "schema": "sonicpad-power-loss-recovery-failure/1",
            "created_utc": _utc_now(),
            "stage": stage, "reason": str(reason),
            "detail": detail if isinstance(detail, dict) else {},
            "file_position": getattr(vsd, "file_position", None),
            "current_file": getattr(getattr(vsd, "current_file", None), "name", None),
            "serial": serial,
        }, 0o600)
        # Bounded evidence retention.
        dirs = sorted([p for p in base.iterdir() if p.is_dir()],
                      key=lambda p: p.name, reverse=True)
        for old in dirs[MAX_EVIDENCE_DIRS:]:
            shutil.rmtree(str(old), ignore_errors=True)
        # Active artifacts are removed only after evidence copy succeeded.
        _clear_active_checkpoint(vsd)
        _write_json(_state_dir() / "power-loss-recovery-last-failure.json", {
            "schema": "sonicpad-power-loss-recovery-failure-summary/1",
            "created_utc": _utc_now(), "stage": stage, "reason": str(reason),
            "evidence_directory": str(target), "file_position": getattr(vsd, "file_position", None),
        }, 0o600)
        return str(target)
    except Exception:
        logging.exception("phase3m failed to preserve recovery evidence")
        return None


def _checkpoint_file_summary(paths, pos):
    return {"coord_exists": paths["coord"].is_file(),
            "file_exists": paths["file"].is_file(),
            "manifest_exists": paths["manifest"].is_file(),
            "file_position": pos}


def _load_manifest(path):
    if not Path(path).is_file():
        return None, "checkpoint manifest missing (legacy or torn checkpoint rejected)"
    doc, err = _read_json(path)
    if err or not isinstance(doc, dict):
        return None, "checkpoint manifest unreadable: %s" % (err or "not an object")
    if doc.get("schema") != CHECKPOINT_SCHEMA:
        return None, "unsupported/stale checkpoint schema"
    if not isinstance(doc.get("generation"), int) or doc["generation"] < 1:
        return None, "checkpoint generation invalid"
    if not isinstance(doc.get("pair_id"), str) or not doc["pair_id"]:
        return None, "checkpoint pair id invalid"
    return doc, None


def _validate_checkpoint(vsd, eventtime):
    """Return {'requested','ok','stage','reason','checkpoint'}; no side effects."""
    requested, why = _checkpoint_requested(vsd)
    if not requested:
        return {"requested": False, "ok": True, "stage": "none",
                "reason": why, "checkpoint": None}
    paths = save_paths(vsd.printer)
    if not paths:
        return {"requested": True, "ok": False, "stage": "paths",
                "reason": "MCU serial unavailable", "checkpoint": None}
    pos = int(getattr(vsd, "file_position", 0) or 0)
    base_detail = _checkpoint_file_summary(paths, pos)
    try:
        policy, policy_sha, policy_reason = _load_policy()
        identity = _printer_identity(vsd.printer)
        manifest, err = _load_manifest(paths["manifest"])
        if err:
            return {"requested": True, "ok": False, "stage": "manifest",
                    "reason": err, "checkpoint": None, "detail": base_detail}
        if manifest.get("serial") != identity["serial"] or \
                manifest.get("slot") != identity["slot"]:
            return {"requested": True, "ok": False, "stage": "slot",
                    "reason": "checkpoint belongs to a different slot/serial",
                    "checkpoint": None, "detail": base_detail}
        try:
            coord_bytes = paths["coord"].read_bytes()
            file_bytes = paths["file"].read_bytes()
        except OSError as exc:
            return {"requested": True, "ok": False, "stage": "stock-files",
                    "reason": "stock checkpoint pair missing/unreadable: %s" % exc,
                    "checkpoint": None, "detail": base_detail}
        if hashlib.sha256(coord_bytes).hexdigest() != \
                (manifest.get("stock_sha256") or {}).get("coordinate") or \
                hashlib.sha256(file_bytes).hexdigest() != \
                (manifest.get("stock_sha256") or {}).get("print_file"):
            return {"requested": True, "ok": False, "stage": "integrity",
                    "reason": "torn checkpoint pair (stock file hashes do not match manifest)",
                    "checkpoint": None, "detail": base_detail}
        try:
            coord_doc = json.loads(coord_bytes.decode("utf-8").splitlines()[0])
            file_doc = json.loads(file_bytes.decode("utf-8"))
        except Exception:
            return {"requested": True, "ok": False, "stage": "parse",
                    "reason": "checkpoint stock files are not valid JSON",
                    "checkpoint": None, "detail": base_detail}
        if int(coord_doc.get("file_position", -1)) != manifest.get("file_position"):
            return {"requested": True, "ok": False, "stage": "pair",
                    "reason": "stock coordinate file disagrees with manifest",
                    "checkpoint": None, "detail": base_detail}
        if file_doc.get("file_path") != (manifest.get("file") or {}).get("canonical_path"):
            return {"requested": True, "ok": False, "stage": "pair",
                    "reason": "stock print-file state disagrees with manifest",
                    "checkpoint": None, "detail": base_detail}
        expected_cfg = {k: identity[k] for k in
                        ("path", "sha256", "model", "kinematics", "mcu_serial",
                         "is_laser", "closure_sha256")}
        if manifest.get("config") != expected_cfg:
            return {"requested": True, "ok": False, "stage": "config",
                    "reason": "printer config/model/kinematics identity changed since checkpoint",
                    "checkpoint": None, "detail": base_detail}
        if policy is None:
            return {"requested": True, "ok": False, "stage": "policy",
                    "reason": policy_reason or "power-loss recovery disabled by policy",
                    "checkpoint": None, "detail": base_detail}
        if policy_sha != manifest.get("policy_sha256"):
            return {"requested": True, "ok": False, "stage": "policy",
                    "reason": "recovery qualification policy changed since checkpoint",
                    "checkpoint": None, "detail": base_detail}
        entry = _select_policy(policy, identity)
        if any(abs(entry[k] - manifest.get("policy", {}).get(k, -1e9)) > 1e-9
               for k in ("safe_z_mm", "clearance_mm", "resume_retract_mm")):
            return {"requested": True, "ok": False, "stage": "policy",
                    "reason": "recovery policy parameters differ from checkpoint",
                    "checkpoint": None, "detail": base_detail}
        if identity["kinematics"] != "cartesian":
            return {"requested": True, "ok": False, "stage": "kinematics",
                    "reason": "kinematics %r not qualified for recovery" % identity["kinematics"],
                    "checkpoint": None, "detail": base_detail}
        ferr = _verify_file_identity(manifest.get("file"), vsd.current_file)
        if ferr:
            return {"requested": True, "ok": False, "stage": "file-identity",
                    "reason": ferr, "checkpoint": None, "detail": base_detail}
        pos = int(manifest.get("file_position", -1))
        size = int((manifest.get("file") or {}).get("size", -1))
        if pos <= 0 or pos >= size:
            return {"requested": True, "ok": False, "stage": "position",
                    "reason": "checkpoint position is outside the print file",
                    "checkpoint": None, "detail": base_detail}
        if not _byte_at_is_newline(manifest["file"]["path"], pos):
            return {"requested": True, "ok": False, "stage": "position",
                    "reason": "checkpoint is not at a complete-command boundary",
                    "checkpoint": None, "detail": base_detail}
        # Validate live geometry/thermal objects against the checkpoint.
        toolhead = vsd.printer.lookup_object("toolhead", None)
        gcode_move = vsd.printer.lookup_object("gcode_move", None)
        if toolhead is None or gcode_move is None:
            raise RecoveryError("live toolhead/gcode_move unavailable")
        ts = toolhead.get_status(eventtime)
        amin, amax = _limits_from_status(ts)
        if amin != manifest["limits"]["minimum"] or amax != manifest["limits"]["maximum"]:
            return {"requested": True, "ok": False, "stage": "geometry",
                    "reason": "printer axis limits changed since checkpoint",
                    "checkpoint": None, "detail": base_detail}
        if ts.get("extra_axes") not in ({}, {"extruder": 3}):
            return {"requested": True, "ok": False, "stage": "tool",
                    "reason": "extra axes/multi-tool are not qualified for recovery",
                    "checkpoint": None, "detail": base_detail}
        if getattr(gcode_move, "axis_map", None) != {
                "X": 0, "Y": 1, "Z": 2, "E": 3}:
            return {"requested": True, "ok": False, "stage": "tool",
                    "reason": "G-code axis map is not standard", "checkpoint": None,
                    "detail": base_detail}
        try:
            current_transform = _transform_state(gcode_move)
        except RecoveryError as exc:
            return {"requested": True, "ok": False, "stage": "transform",
                    "reason": str(exc), "checkpoint": None, "detail": base_detail}
        if current_transform != manifest.get("transform_state"):
            return {"requested": True, "ok": False, "stage": "transform",
                    "reason": "coordinate transform state differs from checkpoint",
                    "checkpoint": None, "detail": base_detail}
        try:
            current_heaters = _heater_snapshot(vsd.printer, ts)
        except RecoveryError as exc:
            return {"requested": True, "ok": False, "stage": "heaters",
                    "reason": str(exc), "checkpoint": None, "detail": base_detail}
        for name in ("extruder", "heater_bed"):
            ch = current_heaters[name]
            sh = (manifest.get("heaters") or {}).get(name) or {}
            if abs(ch["min_temp"] - sh.get("min_temp", -1e9)) > 1e-6 or \
                    abs(ch["max_temp"] - sh.get("max_temp", -1e9)) > 1e-6:
                return {"requested": True, "ok": False, "stage": "heaters",
                        "reason": "validated heater limits changed since checkpoint",
                        "checkpoint": None, "detail": base_detail}
        g = manifest.get("gcode") or {}
        try:
            last = [float(x) for x in g["last_position"]]
            base = [float(x) for x in g["base_position"]]
            homing = [float(x) for x in g["homing_position"]]
            ef = float(g["extrude_factor"]); sf = float(g["speed_factor"])
            speed = float(g["speed"])
        except Exception:
            return {"requested": True, "ok": False, "stage": "gcode-state",
                    "reason": "checkpoint G-code state incomplete",
                    "checkpoint": None, "detail": base_detail}
        if len(last) != 4 or len(base) < 4 or len(homing) < 4 or \
                any(_finite(x) is None for x in last + base[:4] + homing[:4]) or \
                ef <= 0 or sf <= 0 or speed <= 0:
            return {"requested": True, "ok": False, "stage": "gcode-state",
                    "reason": "checkpoint G-code state invalid",
                    "checkpoint": None, "detail": base_detail}
        for i in range(3):
            if not (amin[i] <= last[i] <= amax[i]):
                return {"requested": True, "ok": False, "stage": "position",
                        "reason": "checkpoint position is outside validated axis limits",
                        "checkpoint": None, "detail": base_detail}
        safe_z = entry["safe_z_mm"]; clearance = entry["clearance_mm"]
        if not (amin[2] <= safe_z <= amax[2]):
            return {"requested": True, "ok": False, "stage": "clearance",
                    "reason": "qualified safe_z is outside printer Z limits",
                    "checkpoint": None, "detail": base_detail}
        if last[2] + clearance > safe_z:
            return {"requested": True, "ok": False, "stage": "clearance",
                    "reason": "qualified safe_z does not clear checkpoint Z by clearance_mm",
                    "checkpoint": None, "detail": base_detail}
        # Sheet/material clearance is a qualified-policy precondition (see
        # report); no recovery without an owner-approved safe_z profile.
        return {"requested": True, "ok": True, "stage": "validated",
                "reason": "checkpoint validated", "checkpoint": manifest,
                "detail": base_detail, "policy": entry}
    except RecoveryError as exc:
        return {"requested": True, "ok": False, "stage": "validation",
                "reason": str(exc), "checkpoint": None, "detail": base_detail}
    except Exception as exc:
        logging.exception("phase3m checkpoint validation exception")
        return {"requested": True, "ok": False, "stage": "validation",
                "reason": "%s: %s" % (type(exc).__name__, exc),
                "checkpoint": None, "detail": base_detail}


def _run_recovery(vsd, eventtime, decision):
    """Execute a validated recovery transaction.  Raises on any failure."""
    checkpoint = decision["checkpoint"]
    entry = decision["policy"]
    printer = vsd.printer
    gcode = printer.lookup_object("gcode")
    gm = printer.lookup_object("gcode_move")
    toolhead = printer.lookup_object("toolhead")
    heaters = printer.lookup_object("heaters", None)
    try:
        vsd.print_stats.note_start()
    except Exception:
        pass
    h = checkpoint["heaters"]
    bed = float(h["heater_bed"]["target"])
    nozzle = float(h["extruder"]["target"])
    if bed > 0:
        gcode.run_script("M190 S%s" % _format_temp(bed))
    if nozzle > 0:
        gcode.run_script("M109 S%s" % _format_temp(nozzle))
    # Real full homing establishes physical axis confidence; never fabricate
    # homed state with set_position().
    gcode.run_script("G28")
    ts = toolhead.get_status(eventtime)
    homed = str(ts.get("homed_axes") or "")
    if not all(a in homed for a in "xyz"):
        raise RecoveryError("G28 did not produce verified XYZ homing")
    g = checkpoint["gcode"]
    sx, sy, sz = float(g["last_position"][0]), float(g["last_position"][1]), \
        float(g["last_position"][2])
    safe_z = float(entry["safe_z_mm"])
    gcode.run_script("G90")
    gcode.run_script("G0 Z%.3f F600" % safe_z)
    gcode.run_script("G0 X%.3f Y%.3f F6000" % (sx, sy))
    gcode.run_script("G0 Z%.3f F600" % sz)
    gcode.run_script("M400")
    pos = [float(x) for x in list(toolhead.get_position())[:4]]
    if any(abs(pos[i] - (sx, sy, sz)[i]) > 0.05 for i in range(3)):
        raise RecoveryError("toolhead did not reach validated resume position")
    fan = checkpoint.get("fan_state") or ""
    if fan and re.match(r"^M10[67](?:\s+S\d+)?$", fan):
        gcode.run_script(fan)
    ef = float(g["extrude_factor"])
    saved_last = [float(x) for x in g["last_position"]]
    saved_base = [float(x) for x in g["base_position"]]
    saved_e_gcode = (saved_last[3] - saved_base[3]) / ef
    current_e = pos[3] if len(pos) > 3 else 0.0
    new_base_e = current_e - saved_e_gcode * ef - float(entry["resume_retract_mm"])
    gm.absolute_coord = bool(g["absolute_coord"])
    gm.allow_absolute_extrude = bool(g["absolute_extrude"])
    gm.speed_factor = float(g["speed_factor"])
    gm.speed = float(g["speed"])
    gm.extrude_factor = ef
    gm.homing_position = [float(x) for x in g["homing_position"][:4]]
    gm.base_position = [saved_base[0], saved_base[1], saved_base[2], new_base_e]
    gm.last_position = [sx, sy, sz, current_e]
    vsd.file_position = int(checkpoint["file_position"])
    vsd._phase3m_resumed = True
    vsd._phase3m_generation = int(checkpoint["generation"])
    return True


def _format_temp(value):
    return ("%d" % int(round(value))) if abs(value - round(value)) < 1e-6 else ("%.2f" % value)


def _safe_turn_off_heaters(printer, gcode):
    heaters = printer.lookup_object("heaters", None)
    try:
        if heaters is not None and callable(getattr(heaters, "turn_off_all_heaters", None)):
            heaters.turn_off_all_heaters()
            return "direct"
    except Exception:
        logging.exception("phase3m direct heater-off failed")
    try:
        if gcode is not None and hasattr(gcode, "run_script"):
            gcode.run_script("TURN_OFF_HEATERS")
            return "gcode"
    except Exception:
        logging.exception("phase3m fallback heater-off failed")
    return "failed"


def _notify_m2(owner, name, **data):
    """Optional Phase 3M.2 local event hook; never affects print behavior."""
    try:
        import phase3m2_klipper_compat as m2
        if getattr(m2, "INSTALLED", False):
            m2.emit_for_owner(owner, name, **data)
    except Exception:
        logging.debug("phase3m2 event hook failed", exc_info=True)


def _abort_recovery(vsd, eventtime, stage, reason, detail=None, action="stop"):
    """Stop the job transactionally; never run file G-code or auto-restart."""
    printer = vsd.printer
    gcode = printer.lookup_object("gcode", None)
    message = ("POWER_LOSS_RECOVERY_ABORTED [%s]: %s. Print stopped before "
               "executing file G-code; heaters commanded off; no automatic "
               "restart. Inspect the preserved checkpoint evidence, then "
               "start a new print explicitly." % (stage, reason))
    logging.error("phase3m %s", message)
    try:
        _notify_m2(vsd, "recovery_abort", stage=stage, reason=str(reason))
    except Exception:
        pass
    try:
        gcode.respond_raw("// " + message)
    except Exception:
        pass
    evidence = _quarantine_checkpoint(vsd, stage, reason, detail)
    # Stop any scheduled work and prevent the upstream loop from running.
    try:
        if getattr(vsd, "work_timer", None) is not None:
            vsd.reactor.unregister_timer(vsd.work_timer)
    except Exception:
        pass
    vsd.work_timer = None
    vsd.must_pause_work = True
    vsd.cmd_from_sd = False
    vsd._phase3m_cancelled = True
    vsd._phase3m_recovery_failed = True
    vsd._phase3m_abort_stage = stage
    vsd._phase3m_abort_reason = str(reason)
    vsd._phase3m_abort_evidence = evidence
    cf = getattr(vsd, "current_file", None)
    if cf is not None:
        try:
            cf.close()
        except Exception:
            pass
    vsd.current_file = None
    vsd.file_position = 0
    vsd.file_size = 0
    heater_off = _safe_turn_off_heaters(printer, gcode)
    ps = getattr(vsd, "print_stats", None)
    if ps is not None:
        try:
            if getattr(ps, "print_start_time", None) is None:
                ps.note_start()
        except Exception:
            pass
        try:
            ps.note_error(message)
        except Exception:
            logging.exception("phase3m print_stats note_error failed")
    try:
        _write_json(_state_dir() / "power-loss-recovery-last-failure.json", {
            "schema": "sonicpad-power-loss-recovery-failure-summary/1",
            "created_utc": _utc_now(), "stage": stage, "reason": str(reason),
            "message": message, "evidence_directory": evidence,
            "heater_off": heater_off,
        }, 0o600)
    except Exception:
        pass
    return vsd.reactor.NEVER


# ---------------------------------------------------------------------------
# Runtime capability status and import-time patchers
# ---------------------------------------------------------------------------
_RUNTIME = {"printer": None, "modules": set(), "errors": [],
            "commands": {}, "connect_called": False}


def _runtime_reset_if_needed(printer):
    if _RUNTIME["printer"] is not None and _RUNTIME["printer"] is not printer:
        _RUNTIME.clear()
        _RUNTIME.update({"printer": None, "modules": set(), "errors": [],
                         "commands": {}, "connect_called": False})
    if _RUNTIME["printer"] is None:
        _RUNTIME["printer"] = printer
        try:
            printer.register_event_handler(
                "klippy:connect", lambda: _runtime_on_connect(printer))
        except Exception as exc:
            _RUNTIME["errors"].append("connect handler registration: %s" % exc)


def _mark_module(printer, name):
    _runtime_reset_if_needed(printer)
    _RUNTIME["modules"].add(name)


def _runtime_on_connect(printer):
    if _RUNTIME["connect_called"]:
        return
    _RUNTIME["connect_called"] = True
    try:
        gm = printer.lookup_object("gcode_move", None)
        pr = printer.lookup_object("pause_resume", None)
        if gm is not None and hasattr(gm, "_phase3m_register_commands"):
            gm._phase3m_register_commands()
        if pr is not None and hasattr(pr, "_phase3m_register_commands"):
            pr._phase3m_register_commands()
    except Exception as exc:
        _RUNTIME["errors"].append("command registration: %s" % exc)
        logging.exception("phase3m connect registration failed")
    _write_runtime_status(printer)
    try:
        import phase3m2_klipper_compat as m2
        if getattr(m2, "INSTALLED", False):
            m2.on_connect(printer)
    except Exception:
        logging.exception("phase3m2 connect hook failed")


def _write_runtime_status(printer):
    try:
        serial = mcu_serial_name(printer)
        identity = None
        try:
            identity = _printer_identity(printer)
        except Exception:
            pass
        slot = identity.get("slot") if identity else None
        if slot is None:
            return
        commands = dict(_RUNTIME["commands"])
        patches = {m: (m in _RUNTIME["modules"]) for m in
                   ("gcode_move", "pause_resume", "virtual_sdcard")}
        commands_ok = all(commands.get(c) in ("registered", "existing")
                          for c in ("M600", "SWAP_RESUME"))
        ok = bool(all(patches.values()) and not _RUNTIME["errors"] and commands_ok)
        doc = {
            "schema": STATUS_SCHEMA,
            "ok": ok,
            "pid": os.getpid(),
            "slot": slot,
            "serial": serial,
            "runtime": identity.get("model") if identity else None,
            "patches": patches,
            "commands": commands,
            "errors": list(_RUNTIME["errors"]),
            "updated_utc": _utc_now(),
        }
        _write_json(_state_dir() / ("klipper-compat-slot%d.json" % slot), doc)
    except Exception:
        logging.exception("phase3m runtime status write failed")


def _register_command_if_free(gcode, name, func, desc=None):
    handlers = getattr(gcode, "ready_gcode_handlers", None)
    if handlers is None:
        handlers = getattr(gcode, "commands", {})
    if name in handlers:
        existing = handlers.get(name)
        if not callable(existing):
            _RUNTIME["commands"][name] = "error"
            _RUNTIME["errors"].append("%s existing handler is not callable" % name)
            logging.error("phase3m: %s exists but is not callable", name)
            return "error"
        _RUNTIME["commands"][name] = "existing"
        logging.warning("phase3m: %s already registered; preserving existing command", name)
        return "existing"
    try:
        gcode.register_command(name, func, False, desc)
        handlers = getattr(gcode, "ready_gcode_handlers", handlers)
        if not callable(handlers.get(name)):
            raise RuntimeError("%s handler missing after registration" % name)
        _RUNTIME["commands"][name] = "registered"
        return "registered"
    except Exception as exc:
        _RUNTIME["commands"][name] = "error"
        _RUNTIME["errors"].append("%s registration: %s" % (name, exc))
        logging.exception("phase3m: %s registration failed", name)
        return "error"


def _max_temp_from_axis(axis_value):
    return _finite(axis_value)


def _guard_m600_args(gcode_move, gcmd, x, y, z, e):
    # All values must be finite and the park/lift must remain inside verified
    # axis limits; unknown limits reject rather than guess.
    toolhead = gcode_move.printer.lookup_object("toolhead", None)
    if toolhead is None:
        raise RecoveryError("M600 toolhead unavailable")
    ts = toolhead.get_status(0.0)
    amin, amax = _limits_from_status(ts)
    if any(_finite(v) is None for v in (x, y, z, e)):
        raise RecoveryError("M600 parameters invalid")
    if not (amin[0] <= x <= amax[0]) or not (amin[1] <= y <= amax[1]):
        raise RecoveryError("M600 park position outside validated axis limits")
    if _finite(z) is None or z <= 0 or _finite(e) is None:
        raise RecoveryError("M600 lift/extrude parameters invalid")
    pos = list(toolhead.get_position())
    if _finite(pos[2]) is None or pos[2] + z > amax[2]:
        raise RecoveryError("M600 Z lift exceeds validated Z limit")
    homed = str(ts.get("homed_axes") or "")
    if not all(a in homed for a in "xyz"):
        raise RecoveryError("M600 requires homed XYZ")
    extr = gcode_move.printer.lookup_object("extruder", None)
    if extr is None:
        raise RecoveryError("M600 active extruder unavailable")
    try:
        est = extr.get_status(0.0)
        if not est.get("can_extrude"):
            raise RecoveryError("M600 refused: extruder not hot enough")
    except RecoveryError:
        raise
    except Exception:
        raise RecoveryError("M600 refused: extruder temperature state unavailable")


def patch_gcode_move(module):
    cls = getattr(module, "GCodeMove", None)
    if cls is None or getattr(cls, _PATCH_MARK, False):
        return
    orig_init = cls.__init__

    def init(self, config):
        orig_init(self, config)
        self.is_delta = False
        try:
            section = config.getsection("printer")
            if section and section.get("kinematics") == "delta":
                self.is_delta = True
        except Exception:
            pass
        self.homing_position_bak = list(getattr(self, "homing_position",
                                                [0.0, 0.0, 0.0, 0.0]))
        try:
            self.gcode = self.printer.lookup_object("gcode")
        except Exception:
            self.gcode = None
        _mark_module(self.printer, "gcode_move")

    def register_commands(self):
        if self.gcode is not None:
            _register_command_if_free(
                self.gcode, "SWAP_RESUME", self.cmd_SWAP_RESUME,
                getattr(self, "cmd_SWAP_RESUME_help", None))

    def cmd_swap_resume(self, gcmd):
        printer = self.printer
        pause_resume = printer.lookup_object("pause_resume", None)
        if pause_resume is not None:
            try:
                paused = bool(getattr(pause_resume, "is_paused", False) or
                              getattr(pause_resume, "sd_paused", False))
            except Exception:
                paused = False
            if not paused:
                return
            # Complete M600 -> SWAP_RESUME: one actual resume through the
            # standard PauseResume path, which restores PAUSE_STATE and
            # restarts VirtualSD exactly once.  A second call finds is_paused
            # false and is a no-op.
            if self.saved_states.get("PAUSE_STATE") is None and \
                    self.saved_states.get("M600_state") is not None:
                # Fall back to M600_state only if PAUSE_STATE was never saved.
                try:
                    self.saved_states["PAUSE_STATE"] = self.saved_states["M600_state"]
                except Exception:
                    pass
            pause_resume.cmd_RESUME(gcmd)
        else:
            if self.saved_states.get("PAUSE_STATE") is not None:
                self.gcode.run_script_from_command(
                    "RESTORE_GCODE_STATE NAME=PAUSE_STATE MOVE=1 MOVE_SPEED=50")

    cls.__init__ = init
    cls._phase3m_register_commands = register_commands
    cls.cmd_SWAP_RESUME = cmd_swap_resume
    cls.cmd_SWAP_RESUME_help = "Resume after filament swap"
    setattr(cls, _PATCH_MARK, True)


def patch_pause_resume(module):
    cls = getattr(module, "PauseResume", None)
    if cls is None or getattr(cls, _PATCH_MARK, False):
        return
    orig_init = cls.__init__
    orig_send_resume = getattr(cls, "send_resume_command", None)
    orig_cmd_pause = getattr(cls, "cmd_PAUSE", None)
    orig_cmd_resume = getattr(cls, "cmd_RESUME", None)

    def init(self, config):
        orig_init(self, config)
        self._phase3q_config = config
        self._phase3q_pending_rotation_distance = None
        self._phase3q_pending_gear_ratio = None
        _mark_module(self.printer, "pause_resume")
        # Restore the four stock Creality extruder-settings webhook methods.
        # The stock UI's extrusion-config page calls these exact method names.
        webhooks = self.printer.lookup_object("webhooks", None)
        if webhooks is not None:
            endpoints = getattr(webhooks, "_endpoints", {})
            for path, callback in (
                    ("extruder_rotation_distance",
                     self._phase3q_extruder_rotation_get),
                    ("extruder_gear_ratio",
                     self._phase3q_extruder_gear_get),
                    ("set_extruder_rotation_distance",
                     self._phase3q_extruder_rotation_set),
                    ("set_extruder_gear_ratio",
                     self._phase3q_extruder_gear_set)):
                if path not in endpoints:
                    webhooks.register_endpoint(path, callback)

    def register_commands(self):
        _register_command_if_free(
            self.gcode, "M600", self.cmd_M600, getattr(self, "cmd_M600_help", None))

    def send_resume_command(self):
        # Standard PAUSE/RESUME macros are the original UI path.  Mark the
        # next VirtualSD start as a manual resume so it never enters power-loss
        # recovery; only explicit file-start after process boot checks it.
        was_paused = bool(getattr(self, "sd_paused", False))
        if self.v_sd is not None and was_paused:
            try:
                self.v_sd._phase3m_manual_resume = True
            except Exception:
                pass
            try:
                real_vsd = self.printer.lookup_object("virtual_sdcard", None)
                if real_vsd is not None and real_vsd is not self.v_sd:
                    real_vsd._phase3m_manual_resume = True
            except Exception:
                pass
        if orig_send_resume is not None:
            result = orig_send_resume(self)
        else:
            if self.sd_paused:
                self.v_sd.do_resume()
                self.sd_paused = False
            else:
                self.gcode.respond_info("action:resumed")
            self.pause_command_sent = False
            result = None
        if was_paused:
            _notify_m2(self, "print_resume", source="resume")
        return result

    def cmd_pause(self, gcmd):
        was_paused = bool(getattr(self, "is_paused", False))
        result = orig_cmd_pause(self, gcmd) if orig_cmd_pause else None
        # A pause macro may physically park the head after PAUSE_BASE returns.
        # The pre-pause checkpoint no longer matches the physical state; clear
        # active checkpoint artifacts so power loss during a pause cannot
        # auto-resume from stale geometry.
        try:
            if self.v_sd is not None:
                real_vsd = self.printer.lookup_object("virtual_sdcard", None) or self.v_sd
                real_vsd._phase3m_paused = True
                _clear_active_checkpoint(real_vsd)
        except Exception:
            logging.exception("phase3m pause checkpoint invalidation failed")
        if not was_paused and getattr(self, "is_paused", False):
            _notify_m2(self, "print_pause", source="pause")
        return result

    def cmd_resume(self, gcmd):
        # Stock used respond_info here, so the HTTP resume endpoint returned a
        # misleading success while the print stayed paused.  Raise a command
        # error so Moonraker/UI expose the aborted resume visibly.
        if not getattr(self, "is_paused", False):
            raise gcmd.error("Print is not paused, resume aborted")
        return orig_cmd_resume(self, gcmd) if orig_cmd_resume else None

    def _phase3q_extruder_section(self):
        try:
            return self._phase3q_config.getsection("extruder")
        except Exception:
            return None

    def _phase3q_require_idle(self):
        try:
            ps = self.printer.lookup_object("print_stats", None)
            if ps is not None:
                state = (ps.get_status(self.printer.get_reactor().monotonic()) or
                         {}).get("state")
                if state in ("printing", "paused"):
                    raise self.printer.command_error(
                        "Extruder settings cannot change while print is %s" % state)
        except self.printer.command_error:
            raise
        except Exception:
            pass

    def _phase3q_extruder_rotation_get(self, web_request):
        if self._phase3q_pending_rotation_distance is not None:
            value = float(self._phase3q_pending_rotation_distance)
        else:
            value = 32.473
            section = self._phase3q_extruder_section()
            if section is not None:
                try:
                    value = section.getfloat(
                        "rotation_distance", 32.473, above=0., note_valid=False)
                except Exception:
                    value = 32.473
        result = {"code": 200, "rotation_distance": value}
        web_request.send(result)
        return result

    def _phase3q_extruder_gear_get(self, web_request):
        molecule, denominator = 1.0, 1.0
        if self._phase3q_pending_gear_ratio is not None:
            molecule, denominator = self._phase3q_pending_gear_ratio
        else:
            section = self._phase3q_extruder_section()
            if section is not None:
                try:
                    raw = section.getlists(
                        "gear_ratio", (1.0, 1.0), seps=(":", ","),
                        count=2, parser=float, note_valid=False)
                    if isinstance(raw[0], tuple):
                        raw = raw[0]
                    molecule, denominator = raw
                except Exception:
                    molecule, denominator = 1.0, 1.0
        result = {"code": 200,
                  "gear_ratio": {"Molecule": float(molecule),
                                 "Denominator": float(denominator)}}
        web_request.send(result)
        return result

    def _phase3q_extruder_rotation_set(self, web_request):
        self._phase3q_require_idle()
        try:
            value = float(web_request.get("rotation_distance"))
        except (TypeError, ValueError):
            raise self.printer.command_error("rotation_distance must be numeric")
        if not math.isfinite(value) or value <= 0.0 or value > 1000.0:
            raise self.printer.command_error(
                "rotation_distance must be finite and between 0 and 1000")
        configfile = self.printer.lookup_object("configfile")
        try:
            configfile.set("extruder", "rotation_distance", "%.6g" % value)
        except Exception as exc:
            raise self.printer.command_error(
                "Unable to stage rotation_distance: %s" % exc)
        self._phase3q_pending_rotation_distance = value
        result = {"code": 200, "rotation_distance": value,
                  "persisted": "pending_save_config"}
        web_request.send(result)
        return result

    def _phase3q_extruder_gear_set(self, web_request):
        self._phase3q_require_idle()
        try:
            molecule = float(web_request.get("Molecule"))
            denominator = float(web_request.get("Denominator"))
        except (TypeError, ValueError):
            raise self.printer.command_error("gear_ratio values must be numeric")
        for value in (molecule, denominator):
            if not math.isfinite(value) or value <= 0.0 or value > 10000.0:
                raise self.printer.command_error(
                    "gear_ratio values must be finite and between 0 and 10000")
        configfile = self.printer.lookup_object("configfile")
        try:
            configfile.set("extruder", "gear_ratio",
                           "%g:%g" % (molecule, denominator))
        except Exception as exc:
            raise self.printer.command_error(
                "Unable to stage gear_ratio: %s" % exc)
        self._phase3q_pending_gear_ratio = (molecule, denominator)
        result = {"code": 200, "Molecule": molecule,
                  "Denominator": denominator,
                  "persisted": "pending_save_config"}
        web_request.send(result)
        return result

    def cmd_M600(self, gcmd):
        x = gcmd.get_float("X", 0.)
        y = gcmd.get_float("Y", 0.)
        z = gcmd.get_float("Z", 10.)
        e = gcmd.get_float("E", -20.)
        if self.is_paused:
            gcmd.respond_info("Print already paused")
            return
        if self.v_sd is None or not self.v_sd.is_active():
            raise gcmd.error("M600 requires an active virtual SD print")
        try:
            gm = self.printer.lookup_object("gcode_move")
            _guard_m600_args(gm, gcmd, x, y, z, e)
        except RecoveryError as exc:
            raise gcmd.error(str(exc))
        # Pause first, then mark paused before maneuvers so any script failure
        # leaves the SD paused and resumable rather than inconsistent.
        self.send_pause_command()
        self.is_paused = True
        _notify_m2(self, "print_pause", source="m600")
        try:
            cleared = _clear_active_checkpoint(self)
        except Exception:
            logging.exception("phase3m M600 checkpoint invalidation failed")
            cleared = False
        if not cleared:
            # Never run a filament maneuver while a pre-pause checkpoint could
            # still auto-resume after power loss.  The print remains paused and
            # resumable; the user may RESUME or CANCEL explicitly.
            raise gcmd.error(
                "M600 paused but could not invalidate the active checkpoint; "
                "filament maneuver refused")
        try:
            self.gcode.run_script_from_command("SAVE_GCODE_STATE NAME=M600_state")
            self.gcode.run_script_from_command("SAVE_GCODE_STATE NAME=PAUSE_STATE")
            self.gcode.run_script_from_command(
                "G91\n"
                "G1 E-5 F4000\n"
                "G1 Z%s\n"
                "G90\n"
                "G1 X%s Y%s F3000\n"
                "G0 E10 F6000\n"
                "G0 E%s F6000\n"
                "G92 E0" % (z, x, y, e))
        except Exception:
            logging.exception("phase3m M600 maneuver failed; leaving print paused")
            raise

    cls.__init__ = init
    cls._phase3m_register_commands = register_commands
    cls.send_resume_command = send_resume_command
    cls.cmd_PAUSE = cmd_pause
    cls.cmd_RESUME = cmd_resume
    cls._phase3q_extruder_section = _phase3q_extruder_section
    cls._phase3q_require_idle = _phase3q_require_idle
    cls._phase3q_extruder_rotation_get = _phase3q_extruder_rotation_get
    cls._phase3q_extruder_gear_get = _phase3q_extruder_gear_get
    cls._phase3q_extruder_rotation_set = _phase3q_extruder_rotation_set
    cls._phase3q_extruder_gear_set = _phase3q_extruder_gear_set
    cls.cmd_M600 = cmd_M600
    cls.cmd_M600_help = "Pauses the current print for filament swap"
    setattr(cls, _PATCH_MARK, True)


def _maybe_checkpoint(vsd, eventtime):
    if not print_switch_enabled():
        return
    policy, _sha, _reason = _load_policy()
    if policy is None:
        return
    now = vsd.reactor.monotonic()
    if now < getattr(vsd, "_phase3m_next_checkpoint_time", 0.0):
        return
    try:
        snapshot = _capture_checkpoint(vsd, now)
    except CheckpointDeferred:
        return
    except RecoveryError as exc:
        logging.warning("phase3m checkpoint not available: %s", exc)
        vsd._phase3m_next_checkpoint_time = now + 2.0
        return
    except Exception:
        logging.exception("phase3m checkpoint capture failed")
        vsd._phase3m_next_checkpoint_time = now + 2.0
        return
    if snapshot is None:
        return
    try:
        _write_checkpoint(vsd, snapshot)
        vsd._phase3m_next_checkpoint_time = now + snapshot["policy"]["checkpoint_interval_s"]
    except Exception:
        logging.exception("phase3m checkpoint write failed; keeping prior manifest")
        vsd._phase3m_next_checkpoint_time = now + 2.0


def _phase3m_work_handler(self, eventtime):
    """Copy of pinned RC7 VirtualSD.work_handler with checkpoint hooks."""
    logging.info("Starting SD card print (position %d)", self.file_position)
    self.reactor.unregister_timer(self.work_timer)
    # Recovery decision happens before any file G-code or preheat.
    if not getattr(self, "_phase3m_manual_resume", False):
        decision = _validate_checkpoint(self, eventtime)
        if decision.get("requested"):
            if not decision.get("ok"):
                return _abort_recovery(self, eventtime, decision.get("stage", "validate"),
                                       decision.get("reason", "recovery rejected"),
                                       detail=decision.get("detail"))
            try:
                _run_recovery(self, eventtime, decision)
            except Exception as exc:
                logging.exception("phase3m recovery transaction failed")
                return _abort_recovery(
                    self, eventtime, "recovery", "%s: %s" % (type(exc).__name__, exc),
                    detail={"exception": repr(exc)})
    else:
        self._phase3m_manual_resume = False
    try:
        self.current_file.seek(self.file_position)
    except Exception:
        logging.exception("virtual_sdcard seek")
        self.work_timer = None
        return self.reactor.NEVER
    self.print_stats.note_start()
    _notify_m2(self, "print_start")
    self._phase3m_completed_lines = 0
    self._phase3m_next_checkpoint_time = self.reactor.monotonic()
    self._phase3m_cancelled = False
    gcode_mutex = self.gcode.get_mutex()
    partial_input = ""
    lines = []
    error_message = None
    while not self.must_pause_work:
        # Save only at a complete executed-command boundary.  This runs on the
        # same reactor thread as motion/gcode dispatch; there is no background
        # writer racing cancel, pause or checkpoint replacement.
        _maybe_checkpoint(self, eventtime)
        if not lines:
            try:
                data = self.current_file.read(8192)
            except Exception:
                logging.exception("virtual_sdcard read")
                break
            if not data:
                _notify_m2(self, "print_complete")
                self.current_file.close()
                self.current_file = None
                logging.info("Finished SD card print")
                self.gcode.respond_raw("Done printing file")
                break
            lines = data.split('\n')
            lines[0] = partial_input + lines[0]
            partial_input = lines.pop()
            lines.reverse()
            self.reactor.pause(self.reactor.NOW)
            continue
        if gcode_mutex.test():
            self.reactor.pause(self.reactor.monotonic() + 0.050)
            continue
        self.cmd_from_sd = True
        line = lines.pop()
        if sys.version_info.major >= 3:
            next_file_position = self.file_position + len(line.encode()) + 1
        else:
            next_file_position = self.file_position + len(line) + 1
        self.next_file_position = next_file_position
        try:
            self.gcode.run_script(line)
        except self.gcode.error as exc:
            error_message = str(exc)
            try:
                self.gcode.run_script(self.on_error_gcode.render())
            except Exception:
                logging.exception("virtual_sdcard on_error")
            break
        except Exception:
            logging.exception("virtual_sdcard dispatch")
            break
        self.cmd_from_sd = False
        self.file_position = self.next_file_position
        self._phase3m_completed_lines += 1
        if self.next_file_position != next_file_position:
            try:
                self.current_file.seek(self.file_position)
            except Exception:
                logging.exception("virtual_sdcard seek")
                self.work_timer = None
                return self.reactor.NEVER
            lines = []
            partial_input = ""
    logging.info("Exiting SD card print (position %d)", self.file_position)
    self.work_timer = None
    self.cmd_from_sd = False
    if error_message is not None:
        _notify_m2(self, "print_error", error=error_message)
        self.print_stats.note_error(error_message)
        _clear_active_checkpoint(self)
    elif self.current_file is not None:
        self.print_stats.note_pause()
    else:
        self.print_stats.note_complete()
        _clear_active_checkpoint(self)
    return self.reactor.NEVER


def patch_virtual_sdcard(module):
    cls = getattr(module, "VirtualSD", None)
    if cls is None or getattr(cls, _PATCH_MARK, False):
        return
    orig_init = cls.__init__
    orig_cancel = cls.do_cancel
    orig_cmd_m25 = getattr(cls, "cmd_M25", None)

    def init(self, config):
        orig_init(self, config)
        self._phase3m_manual_resume = False
        self._phase3m_resumed = False
        self._phase3m_cancelled = False
        self._phase3m_recovery_failed = False
        self._phase3m_completed_lines = 0
        self._phase3m_generation = 0
        self._phase3m_next_checkpoint_time = 0.0
        self._phase3m_hash_cache = None
        _mark_module(self.printer, "virtual_sdcard")

    def do_cancel(self):
        self._phase3m_cancelled = True
        try:
            # Call original do_cancel explicitly so the upstream behavior is
            # preserved while active checkpoint artifacts are invalidated.
            result = orig_cancel(self)
            _notify_m2(self, "print_cancel")
            return result
        finally:
            _clear_active_checkpoint(self)
            self._phase3m_manual_resume = False
            self._phase3m_generation = 0

    def cmd_M25(self, gcmd):
        # OrcaSlicer emits M25 at an inserted pause.  Stock VirtualSD.do_pause
        # stops the work timer without entering PauseResume state, so the
        # standard touchscreen/Moonraker RESUME aborts.  Route an active
        # M25 through the real PauseResume command (which captures PAUSE_STATE
        # and emits the local pause event) while preserving stock behavior
        # when no virtual-SD print or pause_resume module exists.
        pause_resume = self.printer.lookup_object("pause_resume", None)
        if (pause_resume is not None and self.work_timer is not None and
                self.current_file is not None):
            return pause_resume.cmd_PAUSE(gcmd)
        if orig_cmd_m25 is not None:
            return orig_cmd_m25(self, gcmd)

    cls.__init__ = init
    cls.work_handler = _phase3m_work_handler
    cls.do_cancel = do_cancel
    cls.cmd_M25 = cmd_M25
    setattr(cls, _PATCH_MARK, True)


_PATCHERS = {
    "extras.gcode_move": patch_gcode_move,
    "extras.pause_resume": patch_pause_resume,
    "extras.virtual_sdcard": patch_virtual_sdcard,
}


def _record_patch_error(message):
    _RUNTIME["errors"].append(message)


def patch_loaded(module):
    fn = _PATCHERS.get(getattr(module, "__name__", ""))
    if fn is not None:
        fn(module)


def install_import_hook():
    """Install the narrow import hook; idempotent and failure-tolerant."""
    import importlib.abc
    import importlib.util

    for name, fn in list(_PATCHERS.items()):
        mod = sys.modules.get(name)
        if mod is not None:
            fn(mod)

    class WrappedLoader(importlib.abc.Loader):
        def __init__(self, orig, fullname):
            self.orig = orig
            self.fullname = fullname

        def create_module(self, spec):
            fn = getattr(self.orig, "create_module", None)
            return fn(spec) if fn is not None else None

        def exec_module(self, module):
            self.orig.exec_module(module)
            try:
                fn = _PATCHERS.get(self.fullname)
                if fn is not None:
                    fn(module)
            except Exception as exc:
                _record_patch_error("%s patch failed: %s: %s" % (
                    self.fullname, type(exc).__name__, exc))
                logging.exception("phase3m patch failed for %s", self.fullname)

    class Finder(importlib.abc.MetaPathFinder):
        def __init__(self):
            self._busy = set()

        def find_spec(self, fullname, path=None, target=None):
            if fullname not in _PATCHERS or fullname in self._busy:
                return None
            if getattr(sys.modules.get(fullname), _PATCH_MARK, False):
                return None
            self._busy.add(fullname)
            try:
                spec = importlib.util.find_spec(fullname)
            finally:
                self._busy.discard(fullname)
            if spec is None or spec.loader is None:
                return None
            spec.loader = WrappedLoader(spec.loader, fullname)
            return spec

    if not any(getattr(f, "_phase3m_finder", False) for f in sys.meta_path):
        finder = Finder()
        finder._phase3m_finder = True
        sys.meta_path.insert(0, finder)


def install():
    install_import_hook()


# Compatibility exports for tooling/tests (not part of the Klipper API).
__all__ = [
    "install", "install_import_hook", "patch_loaded", "patch_gcode_move",
    "patch_pause_resume", "patch_virtual_sdcard", "print_switch_enabled",
    "save_paths", "_validate_checkpoint", "_write_checkpoint",
    "_capture_checkpoint", "_run_recovery", "_runtime_on_connect",
    "_RUNTIME", "CHECKPOINT_SCHEMA", "POLICY_SCHEMA", "STATUS_SCHEMA",
]
