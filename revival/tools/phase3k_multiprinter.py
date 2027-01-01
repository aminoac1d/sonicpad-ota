#!/usr/bin/env python3
"""Native Creality multi-printer status, discovery and batch-safety support.

Stock 1.0.6.54.20 Moonraker exposes ``/machine/multi_machine`` and
``/machine/get_machine_info``; Fluidd uses the former to discover the four
registered printers.  Stock Klipper also maintains
``/mnt/UDISK/.crealityprint/printer<id>_stat`` (0 disconnected, 1 idle,
2 printing) for the vendor MultiPrinterModule and Batch Printing UI.  The RC7
runtime replaced those Creality-patched Klipper/Moonraker trees with upstream
v0.14/v0.11 code, so the endpoints disappeared and the status files went
stale (both registered printers appeared idle even when one was offline).

This module restores the original file/API contracts and adds a fail-closed
guard in front of the original ``multi_print`` call.  It does not implement a
new printer-management UI and never executes a print itself.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import socket
import sys
import time
import urllib.error
import urllib.request

UDISK = "/mnt/UDISK"
CREALITY_DIR = ".crealityprint"
STATE_DIR = "sonicpad/state"
SLOTS = (1, 2, 3, 4)
STATUS_MEANING = {0: "disconnected", 1: "idle", 2: "printing"}
SCHEMA = "sonicpad-multiprinter/1"


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def port_for(slot):
    return 7124 + int(slot)


def slot_dir(slot, udisk=UDISK):
    suffix = "" if int(slot) == 1 else str(int(slot))
    return Path(udisk) / ("printer_config" + suffix)


def serial_link_for(slot, dev_root="/dev/serial/by-id"):
    return str(Path(dev_root) / ("usb_serial_%d" % int(slot)))


def creality_dir(udisk=UDISK):
    return Path(udisk) / CREALITY_DIR


def _parse_flat_yaml(text):
    """Tiny reader for Creality's flat printer_N.yaml / machine.yaml files."""
    out = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line in ("...", "---") or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        out[key.strip()] = value
    return out


def read_registry(udisk=UDISK):
    """Return registered printers keyed by id from printer_{1..4}.yaml."""
    base = creality_dir(udisk)
    out = {}
    for slot in SLOTS:
        p = base / ("printer_%d.yaml" % slot)
        if not p.is_file():
            continue
        try:
            info = _parse_flat_yaml(p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if not info:
            continue
        # An empty YAML mapping ({}) means "not registered"; a real registration
        # always has at least a printer name.
        if not info.get("name") and p.read_text(encoding="utf-8", errors="replace").strip() in ("{}", ""):
            continue
        out[slot] = info
    return out


def read_default_printer(udisk=UDISK):
    p = creality_dir(udisk) / "default_printer.yaml"
    try:
        lines = [ln.strip() for ln in p.read_text(encoding="utf-8", errors="replace").splitlines()
                 if ln.strip() and ln.strip() not in ("...", "---")]
        for line in lines:
            m = re.search(r"(\d+)", line)
            if m:
                value = int(m.group(1))
                if 1 <= value <= 4:
                    return value
    except OSError:
        pass
    return None


def _strip_comment(line):
    pos = line.find("#")
    return line[:pos] if pos >= 0 else line


def read_config_info(path):
    """Parse only the model header, [mcu] serial and [bltouch] z_offset.

    Stock Creality reads the effective z_offset, including values written by
    SAVE_CONFIG at the end of printer.cfg as ``#*# [bltouch]`` /
    ``#*# z_offset = ...`` lines.  The initial Phase 3K parser skipped every
    line beginning with ``#`` and therefore reported ``touch_status=false``
    for an Ender-3 S1 Plus whose z_offset had been saved.  Treat the
    ``#*#`` saved block exactly like active configuration while keeping
    ordinary comments ignored.
    """
    out = {"exists": False, "model": "unknown", "serial": None,
           "bltouch_z_offset": None, "error": None}
    path = Path(path)
    if not path.is_file():
        return out
    out["exists"] = True
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        out["error"] = str(exc)
        return out
    for raw in lines:
        line = raw.strip()
        if raw.startswith("#") and "!" in raw:
            model = raw.split("!", 1)[1].strip()
            if model:
                out["model"] = model
                break
        if line and not raw.startswith("#"):
            break
    section = None
    for raw in lines:
        # SAVE_CONFIG writes active values prefixed with "#*#".  Strip only
        # that machine-generated prefix; a normal comment still starts with
        # "#" and is ignored by _strip_comment().
        if raw.startswith("#*#"):
            s = raw[3:].strip()
        else:
            s = _strip_comment(raw).strip()
        if not s:
            continue
        if s.startswith("[") and s.endswith("]"):
            section = s[1:-1].strip().lower()
            continue
        if section == "mcu":
            m = re.match(r"^serial\s*[:=]\s*(.+)$", s)
            if m and out["serial"] is None:
                out["serial"] = m.group(1).strip().strip('"\'')
        elif section == "bltouch":
            m = re.match(r"^z_offset\s*[:=]\s*([-+0-9.eE]+)", s)
            if m:
                try:
                    out["bltouch_z_offset"] = float(m.group(1))
                except ValueError:
                    pass
    return out


def _resolve_serial_link(path):
    """Return the real tty device for a /dev/serial/by-id symlink."""
    p = Path(path)
    try:
        real = p.resolve(strict=True)
    except OSError:
        return None
    return str(real) if real.exists() else None


def _http_json(url, timeout=0.8):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace")), None
    except Exception as exc:
        return None, "%s: %s" % (type(exc).__name__, exc)


def probe_slot(slot, timeout=0.8):
    """Read-only probe of one slot's Moonraker/Klipper state."""
    base = "http://127.0.0.1:%d" % port_for(slot)
    out = {"slot": int(slot), "port": port_for(slot), "reachable": False,
           "klippy_connected": False, "klippy_state": None,
           "klipper_state": None, "klipper_state_message": None,
           "print_state": None, "config_file": None,
           "software_version": None, "mcu_version": None, "error": None}
    server, err = _http_json(base + "/server/info", timeout)
    if not isinstance(server, dict):
        out["error"] = err or "server/info unavailable"
        return out
    result = server.get("result") or {}
    out["reachable"] = True
    out["klippy_connected"] = bool(result.get("klippy_connected"))
    out["klippy_state"] = result.get("klippy_state")
    if not out["klippy_connected"]:
        out["error"] = "klippy disconnected"
        return out
    info, err = _http_json(base + "/printer/info", timeout)
    if isinstance(info, dict):
        r = info.get("result") or {}
        out["klipper_state"] = r.get("state")
        out["klipper_state_message"] = r.get("state_message")
        out["config_file"] = r.get("config_file")
        out["software_version"] = r.get("software_version")
    else:
        out["error"] = err or "printer/info unavailable"
    if out["klipper_state"] == "ready":
        stats, _serr = _http_json(base + "/printer/objects/query?print_stats", timeout)
        if isinstance(stats, dict):
            ps = ((stats.get("result") or {}).get("status") or {}).get("print_stats")
            if isinstance(ps, dict):
                out["print_state"] = ps.get("state")
        if out["print_state"] is None:
            out["error"] = "print_stats unavailable"
        mcu, _merr = _http_json(base + "/printer/objects/query?mcu", timeout)
        if isinstance(mcu, dict):
            m = ((mcu.get("result") or {}).get("status") or {}).get("mcu")
            if isinstance(m, dict):
                out["mcu_version"] = m.get("mcu_version")
    return out


def slot_identity(slot, registry=None, udisk=UDISK, dev_root="/dev/serial/by-id"):
    """Verify slot registration, config serial path and independent tty."""
    slot = int(slot)
    if registry is None:
        registry = read_registry(udisk)
    expected_serial = serial_link_for(slot, dev_root)
    cfg = slot_dir(slot, udisk) / "printer.cfg"
    cinfo = read_config_info(cfg)
    real_tty = _resolve_serial_link(expected_serial)
    identity = {
        "slot": slot, "registered": slot in registry,
        "config_exists": cinfo["exists"], "config_model": cinfo["model"],
        "expected_serial": expected_serial, "config_serial": cinfo["serial"],
        "serial_matches": cinfo["serial"] == expected_serial,
        "link_exists": Path(expected_serial).exists(),
        "tty": real_tty,
        "ok": False, "reason": None,
    }
    if not identity["registered"]:
        identity["reason"] = "printer is not registered"
    elif not cinfo["exists"]:
        identity["reason"] = "printer.cfg is missing"
    elif not identity["serial_matches"]:
        identity["reason"] = ("printer.cfg serial %r does not match %s" %
                              (cinfo["serial"], expected_serial))
    elif not identity["link_exists"]:
        identity["reason"] = "USB serial link is absent: " + expected_serial
    elif not real_tty:
        identity["reason"] = "USB serial link does not resolve to a tty"
    else:
        identity["ok"] = True
    return identity


def evaluate_slot(slot, udisk=UDISK, registry=None, timeout=0.8,
                  dev_root="/dev/serial/by-id"):
    """Compute original Klipper-compatible status and evidence for one slot."""
    slot = int(slot)
    if registry is None:
        registry = read_registry(udisk)
    ident = slot_identity(slot, registry, udisk, dev_root)
    probe = probe_slot(slot, timeout) if ident["registered"] else None
    status = 0
    reason = ident["reason"]
    if ident["ok"] and probe:
        expected_cfg = str(slot_dir(slot, udisk) / "printer.cfg")
        actual_cfg = probe.get("config_file")
        cfg_ok = False
        if actual_cfg:
            try:
                cfg_ok = os.path.realpath(actual_cfg) == os.path.realpath(expected_cfg)
            except OSError:
                cfg_ok = False
        if not cfg_ok:
            reason = "Moonraker port %d is not serving this slot's config (%r)" % (
                port_for(slot), actual_cfg)
        elif not probe.get("reachable") or not probe.get("klippy_connected"):
            reason = probe.get("error") or "Klipper disconnected"
        elif probe.get("klipper_state") != "ready":
            reason = "Klipper state=%r %s" % (
                probe.get("klipper_state"),
                (probe.get("klipper_state_message") or "").splitlines()[0:1])
        elif probe.get("print_state") in ("printing", "paused"):
            status = 2
            reason = "printing/paused"
        elif probe.get("print_state") in ("standby", "complete", "cancelled"):
            status = 1
            reason = "Klipper ready, print_stats=%s" % probe.get("print_state")
        else:
            reason = "Klipper ready but print_stats state is unknown (%r)" % (
                probe.get("print_state"),)
    elif not ident["registered"]:
        reason = "not registered"
    return {
        "slot": slot, "port": port_for(slot),
        "registered": ident["registered"], "status": status,
        "meaning": STATUS_MEANING[status], "reason": reason,
        "identity": ident,
        "probe": {k: v for k, v in (probe or {}).items() if k != "mcu_version"} if probe else None,
    }


def evaluate_all(udisk=UDISK, timeout=0.8, dev_root="/dev/serial/by-id"):
    reg = read_registry(udisk)
    return {str(s): evaluate_slot(s, udisk, reg, timeout, dev_root) for s in SLOTS}


def _atomic_write_text(path, text, mode=0o640):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp.%d" % os.getpid())
    try:
        with open(str(tmp), "w", encoding="utf-8") as f:
            f.write(text)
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


def status_file_for(slot, udisk=UDISK):
    return creality_dir(udisk) / ("printer%d_stat" % int(slot))


def write_status_file(slot, status, udisk=UDISK):
    p = status_file_for(slot, udisk)
    want = str(int(status))
    try:
        if p.is_file() and p.read_text(encoding="utf-8", errors="replace").strip() == want:
            return False
    except OSError:
        pass
    _atomic_write_text(p, want, 0o640)
    return True


def sync_status_files(udisk=UDISK, timeout=0.8, initial_zero=False, state_dir=None,
                      dev_root="/dev/serial/by-id"):
    """Write accurate printer<N>_stat files for all four slots.

    Unregistered slots are left untouched except that a stale stat file with
    no matching registration is removed, preventing ghost connected printers.
    """
    registry = read_registry(udisk)
    state_dir = Path(state_dir) if state_dir else Path(udisk) / STATE_DIR
    results = {}
    changes = []
    for slot in SLOTS:
        if slot not in registry:
            p = status_file_for(slot, udisk)
            removed = False
            if p.is_file():
                try:
                    p.unlink()
                    removed = True
                except OSError:
                    pass
            results[str(slot)] = {"slot": slot, "registered": False,
                                  "status": 0, "removed_stale_file": removed}
            if removed:
                changes.append({"slot": slot, "status": None, "removed": True})
            continue
        if initial_zero:
            info = {"slot": slot, "registered": True, "status": 0,
                    "meaning": "disconnected", "reason": "boot initialization"}
        else:
            info = evaluate_slot(slot, udisk, registry, timeout, dev_root)
        changed = write_status_file(slot, info["status"], udisk)
        info["changed"] = changed
        results[str(slot)] = info
        if changed:
            changes.append({"slot": slot, "status": info["status"],
                            "reason": info.get("reason")})
    snap = {"schema": SCHEMA, "updated_utc": utc_now(), "slots": results}
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(state_dir / "multiprinter-status.json",
                           json.dumps(snap, indent=2, sort_keys=True) + "\n", 0o644)
        if changes:
            with open(str(state_dir / "multiprinter-status.log"), "a", encoding="utf-8") as log:
                log.write(json.dumps({"utc": utc_now(), "changes": changes},
                                     sort_keys=True) + "\n")
    except OSError:
        pass
    return {"schema": SCHEMA, "updated_utc": snap["updated_utc"],
            "slots": results, "changes": changes}


def _as_int_list(value):
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, (list, tuple)):
                value = parsed
            elif isinstance(parsed, (int, float)) and not isinstance(parsed, bool):
                value = [parsed]
            else:
                value = [x.strip() for x in value.split(",") if x.strip()]
        except Exception:
            value = [x.strip() for x in value.split(",") if x.strip()]
    if not isinstance(value, (list, tuple)):
        return None, "printer_ids must be a list"
    out = []
    for item in value:
        if isinstance(item, bool):
            return None, "invalid printer id: %r" % (item,)
        try:
            num = int(item)
        except (TypeError, ValueError):
            return None, "invalid printer id: %r" % (item,)
        if num < 1 or num > 4:
            return None, "printer id out of range: %r" % (item,)
        if num in out:
            return None, "duplicate printer id: %d" % num
        out.append(num)
    if not out:
        return None, "printer_ids is empty"
    return out, None


def check_multi_print(printer_ids, file_path=None, udisk=UDISK, timeout=0.8,
                      dev_root="/dev/serial/by-id"):
    """Fail-closed batch target validation using independent live slot state."""
    ids, err = _as_int_list(printer_ids)
    if err:
        return {"ok": False, "reason": err, "bad_printers": [], "targets": []}
    registry = read_registry(udisk)
    targets = []
    bad = []
    tty_map = {}
    for slot in ids:
        info = evaluate_slot(slot, udisk, registry, timeout, dev_root)
        ident = info["identity"]
        why = None
        if not info["registered"]:
            why = "not registered"
        elif not ident["ok"]:
            why = ident["reason"]
        elif info["status"] != 1:
            why = info["reason"] or ("status is %s" % info["status"])
        elif ident.get("tty") and ident["tty"] in tty_map:
            why = "same MCU tty %s is already claimed by slot %d" % (
                ident["tty"], tty_map[ident["tty"]])
        stat = status_file_for(slot, udisk)
        try:
            stat_val = stat.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            stat_val = None
        if why is None and stat_val != "1":
            why = "printer status file is not idle/ready (printer%d_stat=%r)" % (
                slot, stat_val)
        row = {"printer_id": slot, "port": port_for(slot),
               "status": info["status"], "registered": info["registered"],
               "serial": ident.get("config_serial"), "tty": ident.get("tty"),
               "machine_name": (registry.get(slot) or {}).get("name"),
               "reason": info["reason"], "ok": why is None}
        if why is not None:
            row["blocked_reason"] = why
            bad.append({"printer_id": slot, "port": port_for(slot),
                        "status": info["status"], "reason": why})
        else:
            tty_map[ident["tty"]] = slot
        targets.append(row)
    if bad:
        reason = "; ".join("USB%d/printer %d: %s" % (b["printer_id"], b["printer_id"], b["reason"])
                           for b in bad)
        return {"ok": False, "reason": "Batch Printing blocked: " + reason,
                "bad_printers": bad, "targets": targets,
                "file_path": file_path}
    return {"ok": True, "reason": "all batch targets are registered, independently "
                                  "mapped and Klipper-ready idle",
            "bad_printers": [], "targets": targets, "file_path": file_path}


def _record_guard(state_dir, info, result, extra=None):
    try:
        state_dir = Path(state_dir)
        state_dir.mkdir(parents=True, exist_ok=True)
        doc = {"schema": "sonicpad-multiprinter-guard/1",
               "updated_utc": utc_now(), "request": info, "result": result}
        if extra:
            doc.update(extra)
        _atomic_write_text(state_dir / "multiprinter-batch-last.json",
                           json.dumps(doc, indent=2, sort_keys=True) + "\n", 0o644)
    except Exception:
        pass


class SonicPadMultiPrinterSafetyMiddleware(object):
    """Fail-closed guard around the original POST /settings/multimachine multi_print."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.udisk = os.environ.get("SONICPAD_MULTIPRINTER_UDISK", UDISK)
        self.dev_root = os.environ.get(
            "SONICPAD_MULTIPRINTER_DEV_ROOT", "/dev/serial/by-id")

    def _extract(self, request):
        try:
            if request.method != "POST" or request.path.rstrip("/") != "/settings/multimachine":
                return None
            raw = request.body
            if not raw:
                return None
            doc = json.loads(raw.decode("utf-8"))
            if not isinstance(doc, dict) or doc.get("method") != "multi_print":
                return None
            params = doc.get("params") or {}
            if not isinstance(params, dict):
                return None
            return {"printer_ids": params.get("printer_ids"),
                    "file_path": params.get("file_path")}
        except Exception:
            return None

    def _error(self, reason, result=None):
        payload = {
            "code": "4331",
            "msg": "Batch Printing blocked: " + reason,
            "data": {"reason": reason, "blocked_printers": (result or {}).get("bad_printers", [])},
        }
        try:
            from django.http import JsonResponse
            return JsonResponse(payload)
        except Exception:
            from django.http import HttpResponse
            return HttpResponse(json.dumps(payload), content_type="application/json")

    def __call__(self, request):
        info = self._extract(request)
        if not info:
            return self.get_response(request)
        state_dir = Path(self.udisk) / STATE_DIR
        try:
            result = check_multi_print(info["printer_ids"], info.get("file_path"),
                                       self.udisk, dev_root=self.dev_root)
        except Exception as exc:
            result = {"ok": False,
                      "reason": "%s: %s" % (type(exc).__name__, exc),
                      "bad_printers": [], "targets": []}
        if not result.get("ok"):
            _record_guard(state_dir, info, result, {"vendor_called": False})
            return self._error(result.get("reason") or "unsafe batch target", result)
        # All targets are independently verified.  Only now reach the original
        # vendor multi_print implementation, preserving its successful response.
        _record_guard(state_dir, info, result, {"vendor_called": True})
        response = self.get_response(request)
        try:
            body = response.content.decode("utf-8", "replace")
            code = (json.loads(body) or {}).get("code") if body else None
            _record_guard(state_dir, info, result,
                          {"vendor_called": True, "vendor_response_code": code})
        except Exception:
            pass
        return response


def _boot_id():
    value = os.environ.get("SONICPAD_BOOT_ID")
    if value:
        return value.strip()
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text(
            encoding="utf-8").strip()
    except OSError:
        return ""


def _runtime_ready_valid(udisk=UDISK):
    """Wait for the selected release + current boot generation.

    An old upper-overlay init script from RC9 can still start this daemon
    against a stale marker.  The daemon itself must not publish status for the
    previous release before runtime_boot has activated and published RC10.
    """
    root = Path(udisk) / "sonicpad"
    ready = root / "state/runtime-ready"
    try:
        current = os.readlink(str(root / "current"))
        values = {}
        for line in ready.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                values[key] = value
        boot = _boot_id()
        return bool(current and boot and values.get("release") == current and
                    values.get("boot_id") == boot)
    except OSError:
        return False


def _daemon(udisk=UDISK, interval=0.8):
    state_dir = Path(udisk) / STATE_DIR
    state_dir.mkdir(parents=True, exist_ok=True)
    lock_path = state_dir / "multiprinter-status.lock"
    lock_file = open(str(lock_path), "a+")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0
    running = [True]

    def _stop(_signum, _frame):
        running[0] = False

    try:
        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)
    except Exception:
        pass
    # If an older overlay init script launched us before the new boot
    # generation is active, wait for a valid marker instead of publishing
    # stale previous-release status.  Bounded so a failed boot still exits.
    wait_until = time.time() + 330.0
    while running[0] and not _runtime_ready_valid(udisk):
        if time.time() >= wait_until:
            return 0
        time.sleep(0.2)
    # Clear stale statuses immediately at service start (original Klipper wrote
    # 0 at startup); the next poll replaces them with live values.
    try:
        sync_status_files(udisk, initial_zero=True, state_dir=state_dir)
    except Exception:
        pass
    while running[0]:
        try:
            sync_status_files(udisk, timeout=0.7, state_dir=state_dir)
        except Exception as exc:
            try:
                with open(str(state_dir / "multiprinter-status.log"), "a", encoding="utf-8") as log:
                    log.write(json.dumps({"utc": utc_now(), "error": str(exc)}) + "\n")
            except OSError:
                pass
        deadline = time.time() + float(interval)
        while running[0] and time.time() < deadline:
            time.sleep(min(0.1, max(0.0, deadline - time.time())))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--udisk", default=UDISK)
    ap.add_argument("--interval", type=float, default=0.8)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("sync-once")
    p_daemon = sub.add_parser("daemon")
    # Accept --interval both before and after the subcommand (the init script
    # historically placed it after "daemon").
    p_daemon.add_argument("--interval", type=float, default=argparse.SUPPRESS)
    sub.add_parser("status")
    p = sub.add_parser("check-batch")
    p.add_argument("--printer-ids", required=True)
    p.add_argument("--file-path", default=None)
    args = ap.parse_args(argv)
    if args.command == "sync-once":
        print(json.dumps(sync_status_files(args.udisk), indent=2, sort_keys=True))
        return 0
    if args.command == "daemon":
        return _daemon(args.udisk, args.interval)
    if args.command == "status":
        print(json.dumps(evaluate_all(args.udisk), indent=2, sort_keys=True))
        return 0
    if args.command == "check-batch":
        res = check_multi_print(args.printer_ids, args.file_path, args.udisk)
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0 if res.get("ok") else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
