#!/usr/bin/env python3
"""Phase 3M.2 local-only Creality reporting/tool compatibility.

The stock Creality Klipper ``extras/tool.py`` spawned a background thread,
pinged ``api.crealitycloud.com`` and then wrote ``/mnt/UDISK/pipe`` for a
vendor cloud daemon.  That external transport is deliberately NOT restored.

This module preserves the local, inspectable part of the contract:

* bounded per-slot JSONL event spool under ``sonicpad/state``;
* stock ``compress_key701`` formatting;
* pure-Python, bounded G-code header metadata read (no subprocess/Pillow);
* an optional in-process mock transport hook for tests/future owner-approved
  transport work.  No TCP/HTTP/DNS/pipe code exists in this module.
"""
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
import uuid

EVENT_SCHEMA = "sonicpad-print-event/1"
DEFAULT_MAX_BYTES = 1024 * 1024

_LOCK = threading.RLock()
_STATE = {
    "slot": None,
    "udisk": None,
    "log_path": None,
    "transport": None,
    "max_bytes": DEFAULT_MAX_BYTES,
    "errors": [],
}


def _utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _udisk():
    return Path(os.environ.get("SONICPAD_UDISK", "/mnt/UDISK"))


def _state_dir(udisk=None):
    return (Path(udisk) if udisk is not None else _udisk()) / "sonicpad" / "state"


def _slot_or_none(slot):
    try:
        value = int(slot)
    except (TypeError, ValueError):
        return None
    return value if 1 <= value <= 4 else None


def configure(slot=None, udisk=None, transport=None, max_bytes=None):
    """Configure the local spool for this Klipper process (one slot)."""
    with _LOCK:
        _STATE["slot"] = _slot_or_none(slot)
        _STATE["udisk"] = str(udisk) if udisk is not None else None
        _STATE["transport"] = transport if callable(transport) else None
        if max_bytes is not None:
            try:
                _STATE["max_bytes"] = max(4096, int(max_bytes))
            except (TypeError, ValueError):
                pass
        if _STATE["slot"] is not None:
            _STATE["log_path"] = str(
                _state_dir(_STATE["udisk"]) /
                ("print-events-slot%d.jsonl" % _STATE["slot"]))
        else:
            _STATE["log_path"] = None
        return status()


def set_transport(transport):
    """Install an in-process test/future transport; no real transport exists."""
    with _LOCK:
        _STATE["transport"] = transport if callable(transport) else None


def status():
    with _LOCK:
        errors = list(_STATE["errors"][-10:])
        return {
            "schema": "sonicpad-phase3m2-tool-status/1",
            "slot": _STATE["slot"],
            "local_spool": _STATE["log_path"],
            "local_only": True,
            "external_transport": "mock" if _STATE["transport"] else "disabled",
            "max_bytes": _STATE["max_bytes"],
            "errors": errors,
        }


def _remember_error(message):
    with _LOCK:
        _STATE["errors"].append(str(message)[:400])
        if len(_STATE["errors"]) > 50:
            del _STATE["errors"][:-50]


def normalize_code(message):
    """Return a stock keyNNN code from a console/JSON message, if present."""
    try:
        match = re.search(r"key\d+", str(message))
    except Exception:
        return None
    return match.group(0) if match else None


def _rotate_if_needed(path, max_bytes):
    try:
        if path.stat().st_size <= max_bytes:
            return
        backup = path.with_name(path.name + ".1")
        try:
            backup.unlink()
        except OSError:
            pass
        os.replace(str(path), str(backup))
    except FileNotFoundError:
        return
    except OSError as exc:
        logging.warning("phase3m2 event spool rotation failed: %s", exc)


def record_event(slot, kind, code=None, data=None, message=None):
    """Append one bounded local event; never performs an external transfer."""
    slot = _slot_or_none(slot)
    record = {
        "schema": EVENT_SCHEMA,
        "event_id": uuid.uuid4().hex,
        "created_utc": _utc_now(),
        "pid": os.getpid(),
        "slot": slot,
        "kind": str(kind),
        "code": normalize_code(code) if code else None,
        "message": (str(message)[:500] if message is not None else None),
        "data": data if isinstance(data, dict) else {},
    }
    if slot is None:
        logging.warning("phase3m2 event skipped: slot identity unavailable (%s)",
                        kind)
        return record
    with _LOCK:
        configured_udisk = _STATE["udisk"]
    path = _state_dir(configured_udisk) / ("print-events-slot%d.jsonl" % slot)
    line = (json.dumps(record, sort_keys=True, ensure_ascii=False,
                       default=str) + "\n").encode("utf-8")
    with _LOCK:
        max_bytes = _STATE["max_bytes"]
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            _rotate_if_needed(path, max_bytes)
            with open(str(path), "ab") as fh:
                fh.write(line)
                fh.flush()
        except Exception as exc:
            logging.exception("phase3m2 local event spool write failed")
            _STATE["errors"].append("spool: %s" % exc)
            if len(_STATE["errors"]) > 50:
                del _STATE["errors"][:-50]
        transport = _STATE["transport"]
    if transport is not None:
        try:
            transport(json.loads(line.decode("utf-8")))
        except Exception as exc:
            logging.exception("phase3m2 mock transport failed")
            _remember_error("transport: %s" % exc)
    return record


def reportInformation(msg, data=None):
    """Local compatibility replacement for stock extras.tool.reportInformation."""
    payload = data if isinstance(data, dict) else {}
    return record_event(_STATE["slot"], "report_information",
                        code=normalize_code(msg), data=payload, message=msg)


def record_local_log(message, slot=None, data=None):
    """Record the local diagnostic effect of stock _record_local_log."""
    use_slot = _slot_or_none(slot) if slot is not None else _STATE["slot"]
    return record_event(use_slot, "local_log", data=data or {},
                        message=message)


def compress_key701(code, data):
    """Exact stock key701 compact payload format, without side effects."""
    if normalize_code(code) != "key701" or not isinstance(data, dict):
        return None
    try:
        jobs = data.get("jobs", [])
        job = jobs[0] if jobs else {}
        metadata = job.get("metadata", {}) or {}
        model_info = metadata.get("model_info", {}) or {}
        return "%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s" % (
            job.get("end_time", 0), job.get("filament_used", 0),
            job.get("filename", ""), job.get("print_duration", 0),
            job.get("start_time", 0), job.get("status", ""),
            job.get("error_msg", ""), job.get("total_duration", 0),
            metadata.get("estimated_time", 0),
            metadata.get("filament_total", 0),
            metadata.get("filament_weight_total", 0),
            metadata.get("first_layer_bed_temp", 0),
            metadata.get("first_layer_extr_temp", 0),
            metadata.get("first_layer_height", 0),
            metadata.get("gcode_end_byte", 0),
            metadata.get("gcode_start_byte", 0),
            metadata.get("layer_count", 0),
            metadata.get("layer_height", 0), metadata.get("modified", 0),
            metadata.get("object_height", 0), metadata.get("size", 0),
            metadata.get("slicer", ""), metadata.get("slicer_version", ""),
            model_info.get("MaterialType", ""),
            model_info.get("MaterialName", ""), model_info.get("MAXX", 0),
            model_info.get("MAXY", 0), model_info.get("MAXZ", 0),
            model_info.get("MINX", 0), model_info.get("MINY", 0),
            model_info.get("MINZ", 0))
    except Exception:
        logging.exception("phase3m2 compress_key701 failed")
        return None


_HEADER_PATTERNS = (
    ("MINX", r"^;MINX:\s*([-+0-9.eE]+)"),
    ("MINY", r"^;MINY:\s*([-+0-9.eE]+)"),
    ("MINZ", r"^;MINZ:\s*([-+0-9.eE]+)"),
    ("MAXX", r"^;MAXX:\s*([-+0-9.eE]+)"),
    ("MAXY", r"^;MAXY:\s*([-+0-9.eE]+)"),
    ("MAXZ", r"^;MAXZ:\s*([-+0-9.eE]+)"),
    ("MachineHeight", r"^;Machine Height:\s*([-+0-9.eE]+)"),
    ("MachineWidth", r"^;Machine Width:\s*([-+0-9.eE]+)"),
    ("MachineDepth", r"^;Machine Depth:\s*([-+0-9.eE]+)"),
)


def parse_print_file_metadata(file_path, max_lines=3000, max_bytes=262144):
    """Read a bounded G-code header locally; never invokes metadata.py/PIL."""
    path = Path(file_path)
    result = {"file": path.name, "metadata": {}}
    try:
        if not path.is_file():
            return result
        with open(str(path), "rb") as fh:
            raw = fh.read(max_bytes)
        text = raw.decode("utf-8", errors="replace")
    except OSError as exc:
        logging.warning("phase3m2 metadata read failed: %s", exc)
        return result
    metadata = result["metadata"]
    for count, line in enumerate(text.splitlines()):
        if count >= max_lines:
            break
        for key, pattern in _HEADER_PATTERNS:
            match = re.match(pattern, line)
            if match and key not in metadata:
                try:
                    metadata[key] = float(match.group(1))
                except (TypeError, ValueError):
                    pass
        match = re.match(r"^;Material name:\s*(.+?)\s*$", line)
        if match and "MaterialName" not in metadata:
            metadata["MaterialName"] = match.group(1)[:160]
    return result


def reportPrintFileInfo(msg, file_path):
    """Local replacement for stock reportPrintFileInfo (metadata only)."""
    data = parse_print_file_metadata(file_path)
    return record_event(_STATE["slot"], "print_file_info",
                        code=normalize_code(msg), data=data, message=msg)
