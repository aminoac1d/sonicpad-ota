#!/usr/bin/env python3
"""Shared SonicPad printer-instance state and safety probes.

This module is imported by the vendor-Python release manager, the health
supervisor and the service controller. It uses only the vendor Python 3.7
standard library and never sends printer commands; it only reads Moonraker
status endpoints and local process/UDS state.
"""
import argparse
import configparser
import http.client
import json
import os
from pathlib import Path
import socket
import stat
import sys

USERDATA = Path(os.environ.get("SONICPAD_UDISK", "/mnt/UDISK"))
STOCK_CONFIG = Path(os.environ.get("SONICPAD_STOCK_CONFIG", "/usr/share/klipper-brain"))
BUSY_STATES = ("printing", "paused")
KNOWN_IDLE_STATES = ("standby", "complete", "cancelled", "error")
SLOT_COUNT = 4
DEFAULT_PORTS = {1: 7125, 2: 7126, 3: 7127, 4: 7128}


def slot_suffix(slot):
    return "" if slot == 1 else str(slot)


def init_suffix(slot):
    """Dot separator used by stock init.d/rc.d service names for slots 2-4."""
    return "" if slot == 1 else "." + str(slot)


def service_enabled(slot, rootfs="/"):
    suffix = init_suffix(slot)
    rcd = Path(rootfs) / "etc/rc.d"
    if rcd.is_dir():
        # rc.d is authoritative when present: removed S links mean disabled.
        for prefix in ("S",):
            if list(rcd.glob(prefix + "*klipper_service" + suffix)) or \
                    list(rcd.glob(prefix + "*moonraker_service" + suffix)):
                return True
        return False
    initdir = Path(rootfs) / "etc/init.d"
    return (initdir / ("moonraker_service" + suffix)).is_file() and \
        (initdir / ("klipper_service" + suffix)).is_file()


def slot_info(slot, userdata=USERDATA, stock=STOCK_CONFIG, rootfs="/"):
    suffix = slot_suffix(slot)
    cfg_dir = Path(userdata) / ("printer_config" + suffix)
    stock_dir = Path(stock) / ("printer_config" + suffix)
    logs_dir = Path(userdata) / ("printer_logs" + suffix)
    printer_cfg = cfg_dir / "printer.cfg"
    moon_cfg = cfg_dir / "moonraker.conf"
    port = DEFAULT_PORTS[slot]
    uds = "/tmp/klippy_uds" + suffix
    if moon_cfg.is_file():
        cp = configparser.ConfigParser(strict=False, interpolation=None)
        try:
            cp.read(str(moon_cfg))
            if cp.has_option("server", "port"):
                parsed = int(cp.get("server", "port").strip())
                if 1 <= parsed <= 65535:
                    port = parsed
            if cp.has_option("server", "klippy_uds_address"):
                parsed_uds = cp.get("server", "klippy_uds_address").strip()
                if parsed_uds:
                    uds = parsed_uds
        except Exception:
            pass
    configured = printer_cfg.is_file() and printer_cfg.stat().st_size > 0
    return {
        "slot": slot,
        "suffix": suffix,
        "config_dir": str(cfg_dir),
        "stock_config_dir": str(stock_dir),
        "logs_dir": str(logs_dir),
        "printer_cfg": str(printer_cfg),
        "moonraker_cfg": str(moon_cfg),
        "port": port,
        "uds": uds,
        "configured": configured,
        "service_enabled": service_enabled(slot, rootfs),
        "klipper_service": "klipper_service" + init_suffix(slot),
        "moonraker_service": "moonraker_service" + init_suffix(slot),
    }


def http_json(port, path, timeout=2.0):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read(262144)
        if resp.status != 200:
            raise RuntimeError("HTTP %d on %s" % (resp.status, path))
        return json.loads(body.decode("utf-8"))
    finally:
        conn.close()


def probe_moonraker(port, timeout=2.0):
    out = {
        "reachable": False,
        "http_ok": False,
        "moonraker_version": None,
        "klippy_connected": None,
        "klippy_state": None,
        "klipper_state": None,
        "klipper_state_message": None,
        "klipper_error": False,
        "print_state": None,
        "print_stats_present": False,
        "error": None,
    }
    try:
        info = http_json(port, "/server/info", timeout)
        result = info.get("result") or {}
        out["reachable"] = True
        out["http_ok"] = True
        out["moonraker_version"] = result.get("moonraker_version")
        out["klippy_connected"] = result.get("klippy_connected")
        out["klippy_state"] = result.get("klippy_state")
    except Exception as e:
        out["error"] = "server_info: %s" % e
        return out
    # Klipper's own state carries config/shutdown errors (for example a
    # missing [include] or MCU prompt) that Moonraker's klippy_state alone may
    # not expose early enough.  This is read-only; /printer/info returns the
    # exact same state_message shown by the UI.
    try:
        info = http_json(port, "/printer/info", timeout)
        result = info.get("result") or {}
        out["klipper_state"] = result.get("state")
        out["klipper_state_message"] = result.get("state_message")
    except Exception:
        # Older test doubles and older Moonraker builds may not expose
        # /printer/info; fall back to the /server/info klippy_state below.
        pass
    effective_state = out.get("klipper_state") or out.get("klippy_state")
    out["klipper_error"] = effective_state == "error" or out.get("klippy_state") == "error"
    try:
        stats = http_json(port, "/printer/objects/query?print_stats", timeout)
        ps = (stats.get("result") or {}).get("status", {}).get("print_stats")
        if isinstance(ps, dict) and "state" in ps:
            out["print_state"] = ps.get("state")
            out["print_stats_present"] = True
        else:
            out["error"] = "print_stats missing"
    except Exception as e:
        out["error"] = "print_stats: %s" % e
    return out


def klipper_process_count(uds):
    try:
        target = os.fsencode(uds)
    except Exception:
        return 0
    count = 0
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            raw = Path("/proc/%s/cmdline" % name).read_bytes()
        except Exception:
            continue
        args = raw.split(b"\0")
        if target in args and any(b"klippy.py" in a for a in args):
            count += 1
    return count


def uds_exists(uds):
    return os.path.exists(uds)


def uds_is_socket(uds):
    try:
        return stat.S_ISSOCK(os.lstat(uds).st_mode)
    except OSError:
        return False


def uds_is_live(uds, timeout=0.5):
    """Return True only when a live process is accepting on this UDS."""
    if not uds_is_socket(uds):
        return False
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(uds)
        return True
    except OSError:
        return False
    finally:
        s.close()


def uds_is_stale(uds):
    """A stale Klipper socket has no owner/process and refuses connections."""
    if not os.path.exists(uds):
        return False
    if not uds_is_socket(uds):
        return False
    return not uds_is_live(uds)


def inspect_slot(slot, userdata=None, stock=None, rootfs="/",
                 timeout=2.0):
    userdata = USERDATA if userdata is None else userdata
    stock = STOCK_CONFIG if stock is None else stock
    info = slot_info(slot, userdata, stock, rootfs)
    probe = probe_moonraker(info["port"], timeout)
    kcount = klipper_process_count(info["uds"])
    uexists = uds_exists(info["uds"])
    stale_uds = bool(kcount == 0 and uexists and uds_is_stale(info["uds"]))
    configured = info["configured"]
    print_state = probe["print_state"]
    out = dict(info)
    out.update({
        "probe": probe,
        "klipper_state": probe.get("klipper_state") or probe.get("klippy_state"),
        "klipper_error": bool(probe.get("klipper_error")),
        "klipper_processes": kcount,
        "uds_exists": uexists,
        "stale_uds": stale_uds,
        "moonraker_reachable": probe["reachable"],
        "klipper_expected": bool(configured and info["service_enabled"]),
        "moonraker_expected": bool(info["service_enabled"]),
    })
    if configured:
        if print_state in BUSY_STATES:
            state = "busy"
        elif probe["reachable"]:
            if print_state in KNOWN_IDLE_STATES:
                if probe["klippy_connected"] is True:
                    state = "idle"
                elif kcount == 0 and (not uexists or stale_uds):
                    state = "failed"
                else:
                    state = "unknown"
            else:
                state = "unknown"
        else:
            if kcount > 0:
                state = "unknown"
            elif stale_uds:
                state = "failed"
            elif uexists:
                state = "unknown"
            else:
                state = "failed"
    else:
        if kcount > 0 or (uexists and not stale_uds):
            state = "unknown"
        elif print_state in BUSY_STATES:
            state = "busy"
        elif probe["reachable"]:
            state = "unused"
        else:
            state = "unused"
    out["state"] = state
    out["service_failure"] = bool(
        (info["service_enabled"] and not probe["reachable"]) or
        (configured and (kcount == 0 or not uexists))
    )
    return out


def inspect_all(userdata=None, stock=None, rootfs="/", timeout=2.0):
    userdata = USERDATA if userdata is None else userdata
    stock = STOCK_CONFIG if stock is None else stock
    slots = [inspect_slot(i, userdata, stock, rootfs, timeout)
             for i in range(1, SLOT_COUNT + 1)]
    configured = [s for s in slots if s["configured"]]
    unused = [s for s in slots if not s["configured"]]
    busy = [s for s in slots if s["state"] == "busy"]
    unknown = [s for s in configured if s["state"] == "unknown"]
    failed = [s for s in configured if s["state"] == "failed"]
    stale_uds = [s["slot"] for s in slots if s.get("stale_uds")]
    return {
        "schema": "sonicpad-printer-state/1",
        "userdata": str(userdata),
        "slots": slots,
        "configured_slots": [s["slot"] for s in configured],
        "unused_slots": [s["slot"] for s in unused],
        "busy_slots": [s["slot"] for s in busy],
        "unknown_slots": [s["slot"] for s in unknown],
        "failed_slots": [s["slot"] for s in failed],
        "stale_uds_slots": stale_uds,
        "safe_to_restart": not busy and not unknown,
        "success": not busy and not unknown and not failed,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--userdata", default=str(USERDATA))
    ap.add_argument("--stock-config", default=str(STOCK_CONFIG))
    ap.add_argument("--rootfs", default="/")
    ap.add_argument("--timeout", type=float, default=2.0)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("check")
    p = sub.add_parser("slot")
    p.add_argument("--slot", type=int, required=True)
    args = ap.parse_args(argv)
    if args.command == "slot":
        if args.slot < 1 or args.slot > SLOT_COUNT:
            return 2
        result = inspect_slot(args.slot, args.userdata, args.stock_config,
                              args.rootfs, args.timeout)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    result = inspect_all(args.userdata, args.stock_config, args.rootfs,
                         args.timeout)
    print(json.dumps(result, indent=2, sort_keys=True))
    if args.command == "check":
        if result["busy_slots"]:
            return 1
        if result["unknown_slots"]:
            return 2
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
