#!/usr/bin/env python3
"""Phase 3M.2 local Creality lifecycle/event compatibility for Klipper.

This is a local-only bridge, loaded by the existing Klipper sitecustomize after
the Phase 3M.1 safety layer.  It never performs network I/O, never writes the
stock cloud pipe, never starts a capture/gphoto process, never injects motion,
and never changes heaters, flow or pause state from AI results.

It provides:

* bounded per-slot local JSON event/spool records for the stock lifecycle,
  pause/resume/cancel, runout, probe-calibrate, bed-mesh-save and error hooks;
* stock-compatible ``extras.tool`` functions backed by local-only storage
  (``reportInformation``, ``record_local_log``, ``compress_key701``);
* explicit local capability status for camera/SLR/LIDA hardware gaps so missing
  hardware is reported as unavailable/blocked rather than success.

Moonraker's SQL history remains the single authoritative local history store;
no history row is written or synthesized here.
"""
import importlib
import importlib.abc
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time

import phase3m2_tool as tool

INSTALLED = False
STATUS_SCHEMA = "sonicpad-klipper-m2-status/1"
_PATCH_MARK = "_phase3m2_patched"
_STATE_LOCK = threading.Lock()
_RUNTIME = {"patches": set(), "errors": [], "printers": set()}
_ACTIVE = {}


def _udisk():
    return Path(os.environ.get("SONICPAD_UDISK", "/mnt/UDISK"))


def _state_dir():
    return _udisk() / "sonicpad" / "state"


def _dev_root():
    return Path(os.environ.get("SONICPAD_M2_DEV_ROOT", "/dev"))


def _utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _finite(value):
    try:
        import math
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _basename(path):
    if not path:
        return ""
    try:
        return os.path.basename(str(path).replace("\\", "/"))
    except Exception:
        return ""


def _printer_slot(printer):
    try:
        args = printer.get_start_args() or {}
    except Exception:
        args = {}
    cfg = args.get("config_file") or args.get("config") or args.get("printer_cfg")
    if cfg:
        match = re.search(r"printer_config(\d*)", str(cfg))
        if match:
            slot = int(match.group(1) or "1")
            if 1 <= slot <= 4:
                return slot
    try:
        import phase3m_klipper_compat as m1
        slot = int(m1._printer_identity(printer)["slot"])
        if 1 <= slot <= 4:
            return slot
    except Exception:
        pass
    try:
        serial = getattr(getattr(printer.lookup_object("mcu", None), "_serial", None),
                         "serial_dev", None)
        port = getattr(serial, "port", "") or ""
        match = re.search(r"usb_serial_(\d+)$", str(port))
        if match and 1 <= int(match.group(1)) <= 4:
            return int(match.group(1))
    except Exception:
        pass
    apiserver = str(args.get("apiserver", "") or "")
    if apiserver:
        match = re.search(r"printer_config(\d*)", apiserver)
        if match:
            slot = int(match.group(1) or "1")
            if 1 <= slot <= 4:
                return slot
        if apiserver[-1:].isdigit() and 1 <= int(apiserver[-1]) <= 4:
            return int(apiserver[-1])
    return None


def _configure_printer(printer):
    slot = _printer_slot(printer)
    if slot is not None:
        try:
            tool.configure(slot=slot, udisk=_udisk())
        except Exception:
            logging.exception("phase3m2 tool configure failed")
    return slot


def _active_key(printer, slot):
    return (id(printer), slot)


def _print_stats_status(printer):
    try:
        ps = printer.lookup_object("print_stats", None)
        if ps is None:
            return {}
        return ps.get_status(printer.get_reactor().monotonic()) or {}
    except Exception:
        try:
            ps = printer.lookup_object("print_stats", None)
            return ps.get_status(0.0) or {}
        except Exception:
            return {}


def _summary_payload(printer, slot, status, error=""):
    state = _ACTIVE.get(_active_key(printer, slot), {}) or {}
    pstats = _print_stats_status(printer)
    filename = (pstats.get("filename") or state.get("filename") or "")
    filename = _basename(filename) or filename
    total_duration = _finite(pstats.get("total_duration")) or 0.0
    print_duration = _finite(pstats.get("print_duration")) or 0.0
    filament_used = _finite(pstats.get("filament_used")) or 0.0
    end_time = time.time()
    start_time = state.get("started_wall")
    if start_time is None:
        start_time = end_time - total_duration
    job = {
        "end_time": end_time,
        "filament_used": filament_used,
        "filename": filename,
        "print_duration": print_duration,
        "start_time": start_time,
        "status": status,
        "error_msg": str(error or "")[:500],
        "total_duration": total_duration,
        "metadata": {},
    }
    payload = {"count": 1, "jobs": [job]}
    return {
        "slot": slot,
        "filename": filename,
        "status": status,
        "print": payload,
        "compressed_key701": tool.compress_key701("key701", payload),
    }


def _emit(printer, name, **data):
    if printer is None:
        return None
    slot = _printer_slot(printer)
    if slot is None:
        logging.warning("phase3m2 event %s skipped: slot unknown", name)
        return None
    if tool.status().get("slot") != slot:
        _configure_printer(printer)
    key = _active_key(printer, slot)
    code = None
    payload = dict(data)
    try:
        if name == "print_start":
            state = _ACTIVE.get(key)
            if isinstance(state, dict) and state.get("active"):
                # A PAUSE/RESUME or M600 resume re-enters the work handler with
                # the same file.  It is a resume, not a second job start.
                return None
            vsd = getattr(printer, "lookup_object", lambda *_: None)(
                "virtual_sdcard", None)
            filename = ""
            file_size = 0
            try:
                if vsd is not None and getattr(vsd, "current_file", None) is not None:
                    filename = _basename(vsd.current_file.name)
                    file_size = int(getattr(vsd, "file_size", 0) or 0)
            except Exception:
                pass
            if not filename:
                filename = _basename(payload.get("filename", ""))
            _ACTIVE[key] = {
                "active": True, "started_wall": time.time(),
                "filename": filename, "file_size": file_size,
            }
            payload.update({"filename": filename, "file_size": file_size})
            kind = "print_start"
        elif name == "print_complete":
            state = _ACTIVE.get(key)
            if not (isinstance(state, dict) and state.get("active")):
                return None
            payload = _summary_payload(printer, slot, "completed")
            code = "key701"
            kind = "print_complete"
            _ACTIVE.pop(key, None)
        elif name == "print_cancel":
            state = _ACTIVE.get(key)
            if isinstance(state, dict) and state.get("active"):
                payload = _summary_payload(printer, slot, "cancelled")
                code = "key701"
                kind = "print_cancel"
                _ACTIVE.pop(key, None)
            else:
                payload = {"filename": _basename(payload.get("filename", ""))}
                kind = "print_cancel_ack"
        elif name == "print_error":
            state = _ACTIVE.get(key)
            if isinstance(state, dict) and state.get("active"):
                payload = _summary_payload(
                    printer, slot, "error", payload.get("error", ""))
                code = "key701"
                kind = "print_error"
                _ACTIVE.pop(key, None)
            else:
                payload = {"error": str(payload.get("error", ""))[:500]}
                kind = "print_error"
        elif name == "print_pause":
            state = _ACTIVE.get(key) or {}
            source = payload.get("source", "pause")
            payload = {"filename": state.get("filename", ""), "source": source}
            # Stock M600 pauses without emitting key601; standard PAUSE emits it.
            code = None if source == "m600" else "key601"
            kind = "print_pause"
        elif name == "print_resume":
            state = _ACTIVE.get(key) or {}
            payload = {"filename": state.get("filename", ""),
                       "source": payload.get("source", "resume")}
            code = "key602"
            kind = "print_resume"
        elif name == "recovery_abort":
            payload = {"stage": str(payload.get("stage", "")),
                       "reason": str(payload.get("reason", ""))[:500]}
            _ACTIVE.pop(key, None)
            kind = "recovery_abort"
        elif name == "filament_runout":
            code = "key605"
            kind = "filament_runout"
        elif name == "probe_calibrated":
            code = "key607"
            kind = "probe_calibrated"
        elif name == "bed_mesh_saved":
            code = "key606"
            kind = "bed_mesh_saved"
        elif name == "error_message":
            code = payload.get("code")
            kind = "error_message"
        elif name == "m600_complete":
            kind = "m600_complete"
        else:
            kind = str(name)
        return tool.record_event(slot, kind, code=code, data=payload)
    except Exception:
        logging.exception("phase3m2 emit failed for %s", name)
        return None


def emit_for_owner(owner, name, **data):
    """Called from the Phase 3M.1 lifecycle hooks; never raises."""
    try:
        printer = getattr(owner, "printer", None)
        return _emit(printer, name, **data)
    except Exception:
        logging.debug("phase3m2 owner emit failed", exc_info=True)
        return None


def _read_lida_config_flags(udisk):
    path = udisk / ".crealityprint" / "lida_config.yaml"
    try:
        if not path.is_file() or path.stat().st_size > 65536:
            return False, False
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False, False
    enabled = bool(re.search(
        r"(?im)^\s*(?:first_layer_switch|flow_switch)\s*:\s*(?:true|1)\b", text))
    pause = bool(re.search(
        r"(?im)^\s*is_error_pause\s*:\s*(?:true|1)\b", text))
    return enabled, pause


def capabilities(udisk=None, dev_root=None, path_env=None):
    """Return explicit local capability state without touching hardware."""
    base = Path(udisk) if udisk is not None else _udisk()
    dev = Path(dev_root) if dev_root is not None else _dev_root()
    env = path_env if path_env is not None else os.environ.get("PATH", "")
    video0 = (dev / "video0").exists()
    video1 = (dev / "video1").exists()
    lida_hw = (dev / "ttyLaser").exists()
    lida_cfg = base / ".crealityprint" / "lida_config.yaml"
    lida_enabled, lida_pause = _read_lida_config_flags(base)
    gphoto = bool(shutil.which("gphoto2", path=env))
    slr_cfg = base / ".crealityprint" / "slr_camera.yaml"
    if not lida_cfg.is_file():
        lida = {"config_present": False, "hardware": lida_hw,
                "enabled_in_config": False, "mode": "not_configured",
                "auto_pause_enabled": False,
                "reason": "lida_config.yaml absent"}
    elif not lida_hw:
        lida = {"config_present": True, "hardware": False,
                "enabled_in_config": lida_enabled, "mode": "unavailable",
                "auto_pause_enabled": False,
                "reason": "missing /dev/ttyLaser; LIDA hardware unavailable"}
    else:
        lida = {"config_present": True, "hardware": True,
                "enabled_in_config": lida_enabled, "mode": "blocked",
                "auto_pause_enabled": False,
                "reason": "LIDA requires backend/AI and motion/pause safety "
                          "qualification; automatic print control is disabled"}
    if not slr_cfg.is_file() and not gphoto:
        slr_mode = "unavailable"
        slr_reason = "slr_camera.yaml and gphoto2 binary unavailable"
    else:
        slr_mode = "blocked"
        slr_reason = ("stock SLR/timelapse hooks inject motion and unjoined "
                      "gphoto threads; disabled pending hardware and safety "
                      "qualification")
    return {
        "camera": {
            "video0": video0, "video1": video1,
            "mode": "device_present_unverified" if video0 else "unavailable",
            "stream_test": "not_performed",
        },
        "lida": lida,
        "slr": {
            "config_present": slr_cfg.is_file(),
            "gphoto2_binary": gphoto, "mode": slr_mode,
            "motion_injection": False, "reason": slr_reason,
        },
        "timelapse": {
            "upstream_component": "moonraker.components.timelapse",
            "stock_klipper_capture_triggers": "disabled",
            "motion_injection": False,
        },
        "cloud": {
            "external_transport": "disabled", "local_events": True,
            "stock_pipe_written": False,
        },
    }


def _write_status(printer):
    try:
        slot = _printer_slot(printer)
        if slot is None:
            return None
        doc = {
            "schema": STATUS_SCHEMA,
            "pid": os.getpid(),
            "slot": slot,
            "updated_utc": _utc_now(),
            "patches": sorted(_RUNTIME["patches"]),
            "errors": list(_RUNTIME["errors"][-20:]),
            "tool": tool.status(),
            "capabilities": capabilities(),
            "local_only": True,
            "external_network": False,
        }
        target = _state_dir() / ("klipper-m2-slot%d.json" % slot)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(".%s.%d.tmp" % (target.name, os.getpid()))
        try:
            tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
            os.chmod(str(tmp), 0o640)
            os.replace(str(tmp), str(target))
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
        return doc
    except Exception:
        logging.exception("phase3m2 status write failed")
        return None


def on_connect(printer):
    """Register local lifecycle hooks and emit reconnect/status once per printer."""
    try:
        slot = _configure_printer(printer)
        if slot is None:
            return
        if not getattr(printer, "_phase3m2_hooked", False):
            def _ready():
                try:
                    tool.record_local_log("printer_ready", slot=slot)
                    _write_status(printer)
                except Exception:
                    logging.exception("phase3m2 ready hook failed")

            def _shutdown():
                try:
                    tool.record_local_log("invoke_shutdown", slot=slot)
                    _write_status(printer)
                except Exception:
                    logging.exception("phase3m2 shutdown hook failed")

            def _disconnect():
                try:
                    tool.record_local_log("disconnect", slot=slot)
                except Exception:
                    logging.exception("phase3m2 disconnect hook failed")

            printer.register_event_handler("klippy:ready", _ready)
            printer.register_event_handler("klippy:shutdown", _shutdown)
            printer.register_event_handler("klippy:disconnect", _disconnect)
            setattr(printer, "_phase3m2_hooked", True)
        tool.record_local_log("reconnect", slot=slot)
        _write_status(printer)
    except Exception:
        logging.exception("phase3m2 connect hook failed")


def _patch_print_stats(module):
    cls = getattr(module, "PrintStats", None)
    if cls is None or getattr(cls, _PATCH_MARK, False):
        return
    orig_init = cls.__init__

    def init(self, config):
        orig_init(self, config)
        try:
            printer = config.get_printer()
            setattr(self, "_phase3m2_printer", printer)
            _printer_slot(printer)
        except Exception:
            pass
        _RUNTIME["patches"].add("print_stats")

    cls.__init__ = init
    setattr(cls, _PATCH_MARK, True)


def _patch_filament(module):
    cls = getattr(module, "RunoutHelper", None)
    if cls is None or getattr(cls, _PATCH_MARK, False):
        return
    orig = cls._runout_event_handler

    def _runout_event_handler(self, eventtime):
        result = orig(self, eventtime)
        _emit(self.printer, "filament_runout")
        return result

    cls._runout_event_handler = _runout_event_handler
    setattr(cls, _PATCH_MARK, True)
    _RUNTIME["patches"].add("filament_switch_sensor")


def _patch_probe(module):
    cls = getattr(module, "ProbeCommandHelper", None)
    if cls is None or getattr(cls, _PATCH_MARK, False):
        return
    orig = cls.probe_calibrate_finalize

    def probe_calibrate_finalize(self, mpresult):
        result = orig(self, mpresult)
        try:
            if mpresult is not None:
                ppos, offsets = self.probe_calibrate_info
                z_offset = offsets[2] - mpresult.bed_z + ppos.bed_z
                _emit(self.printer, "probe_calibrated",
                      z_offset=float(z_offset))
        except Exception:
            logging.exception("phase3m2 probe event failed")
        return result

    cls.probe_calibrate_finalize = probe_calibrate_finalize
    setattr(cls, _PATCH_MARK, True)
    _RUNTIME["patches"].add("probe")


def _patch_bed_mesh(module):
    cls = getattr(module, "ProfileManager", None)
    if cls is None or getattr(cls, _PATCH_MARK, False):
        return
    orig = cls.save_profile

    def save_profile(self, prof_name):
        result = orig(self, prof_name)
        try:
            z_mesh = self.bedmesh.get_mesh()
            if z_mesh is not None:
                matrix = z_mesh.get_probed_matrix()
                z_values = ""
                for line in matrix:
                    z_values += "\n  "
                    for p in line:
                        z_values += "%.6f, " % p
                    z_values = z_values[:-2]
                _emit(self.printer, "bed_mesh_saved", points=z_values)
        except Exception:
            logging.exception("phase3m2 bed_mesh event failed")
        return result

    cls.save_profile = save_profile
    setattr(cls, _PATCH_MARK, True)
    _RUNTIME["patches"].add("bed_mesh")


def _patch_gcode(module):
    cls = getattr(module, "GCodeDispatch", None)
    if cls is None or getattr(cls, _PATCH_MARK, False):
        return
    orig = getattr(cls, "_respond_error", None)
    if orig is None:
        return

    def _respond_error(self, msg):
        try:
            code = tool.normalize_code(msg)
            if code:
                _emit(self.printer, "error_message", code=code,
                      message=str(msg)[:500])
        except Exception:
            logging.debug("phase3m2 gcode error event failed", exc_info=True)
        return orig(self, msg)

    cls._respond_error = _respond_error
    setattr(cls, _PATCH_MARK, True)
    _RUNTIME["patches"].add("gcode")


_PATCHERS = {
    "extras.print_stats": _patch_print_stats,
    "extras.filament_switch_sensor": _patch_filament,
    "extras.probe": _patch_probe,
    "extras.bed_mesh": _patch_bed_mesh,
    "extras.gcode": _patch_gcode,
    "gcode": _patch_gcode,
}


class _ExistingModuleLoader(importlib.abc.Loader):
    def create_module(self, spec):
        return tool

    def exec_module(self, module):
        return None


class _ToolFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname != "extras.tool":
            return None
        return importlib.util.spec_from_loader(fullname, _ExistingModuleLoader())


def patch_loaded(module):
    fn = _PATCHERS.get(getattr(module, "__name__", ""))
    if fn is not None:
        try:
            fn(module)
        except Exception as exc:
            _RUNTIME["errors"].append("%s patch: %s" % (
                getattr(module, "__name__", "?"), exc))
            logging.exception("phase3m2 patch failed")


def install():
    """Install local Klipper hooks; idempotent and failure-isolated."""
    global INSTALLED
    INSTALLED = True
    for name, fn in list(_PATCHERS.items()):
        module = sys.modules.get(name)
        if module is not None:
            try:
                fn(module)
            except Exception as exc:
                _RUNTIME["errors"].append("%s patch: %s" % (name, exc))
                logging.exception("phase3m2 module patch failed")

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
                _RUNTIME["errors"].append("%s patch: %s" % (
                    self.fullname, exc))
                logging.exception("phase3m2 patch failed for %s", self.fullname)

    class Finder(importlib.abc.MetaPathFinder):
        def __init__(self):
            self._busy = set()

        def find_spec(self, fullname, path=None, target=None):
            if fullname not in _PATCHERS or fullname in self._busy:
                return None
            module = sys.modules.get(fullname)
            if module is not None and getattr(module, _PATCH_MARK, False):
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

    if not any(getattr(f, "_phase3m2_tool_finder", False) for f in sys.meta_path):
        tool_finder = _ToolFinder()
        tool_finder._phase3m2_tool_finder = True
        sys.meta_path.insert(0, tool_finder)
    if not any(getattr(f, "_phase3m2_klipper_finder", False)
               for f in sys.meta_path):
        finder = Finder()
        finder._phase3m2_klipper_finder = True
        sys.meta_path.insert(0, finder)
    _RUNTIME["patches"].add("tool")


__all__ = [
    "install", "patch_loaded", "emit_for_owner", "on_connect", "capabilities",
    "STATUS_SCHEMA", "INSTALLED",
]
