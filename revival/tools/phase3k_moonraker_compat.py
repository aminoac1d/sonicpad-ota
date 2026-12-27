#!/usr/bin/env python3
"""Restore Creality's stock Moonraker multi-printer API in the RC7 runtime.

Stock 1.0.6.54.20 ``moonraker/components/machine.py`` registered:

* ``GET /machine/multi_machine`` -> ``{"result":{"multi_printer_info":[...]}}``
  (consumed by Fluidd's printer selector)
* ``GET /machine/get_machine_info`` -> machine/screen information

The RC7 release replaced that Creality-patched Moonraker with upstream v0.11,
which has neither handler.  This module is loaded by the Moonraker process via
a compatibility sitecustomize and appends the two original endpoints to the
upstream Machine component.  Status is read from live slot identity/state via
phase3k_multiprinter (not blindly from a stale file); the status files used by
the vendor backend are maintained separately by the status daemon.
"""
import asyncio
import json
import logging
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time
import urllib.request

try:
    import phase3k_multiprinter as MP
except ImportError:  # source-tree tests
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import phase3k_multiprinter as MP

try:
    import printer_list
except ImportError:
    try:
        import phase3k_printer_list as printer_list
    except ImportError:
        printer_list = None

UDISK = os.environ.get("SONICPAD_MULTIPRINTER_UDISK", MP.UDISK)
DEV_ROOT = os.environ.get("SONICPAD_MULTIPRINTER_DEV_ROOT", "/dev/serial/by-id")

RELAX_MAP = {
    "Ender-3 S1": 0, "Ender-3 S1 Pro": 0, "Ender-3 V2": 0, "Ender-3 Pro": 0,
    "Ender-3 V2 Neo": 0, "Ender-3 Max": 0, "Ender-3 Max Neo": 0,
    "Ender-3 S1 Plus": 0, "CR-10 Smart": 0, "CR-10S Pro V2": 0,
    "CR-10 V3": 0, "Ender-5 S1": 1, "Ender-5 Plus": 1, "Ender-5 Pro": 1,
    "Ender-6": 1, "Ender-7": 1, "CR-10": 0, "CR-10 S4": 0, "CR-10 S5": 0,
    "CR-10 Smart Pro": 0, "CR-6 Max": 0, "CR-6 SE": 0, "Prusa mini": 0,
    "CR-200B": 1, "CR-30": 1, "Sermoon D1": 1,
}


def get_host_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        finally:
            s.close()
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


def _image_for_model(model):
    if model == "Ender-3 Laser":
        return "klipper-brain_printer_config/png/Ender3-Laser.png"
    if printer_list is not None and model:
        for group in printer_list.PRINTER_LIST.values():
            for entries in group.values():
                for entry in entries:
                    if entry.get("printer_model") == model:
                        return entry.get("image") or "klipper-brain_printer_config/png/other.png"
    return "klipper-brain_printer_config/png/other.png"


def _image_path(model, ip=None):
    ip = ip or get_host_ip()
    return "http://%s:9005/%s" % (ip, _image_for_model(model))


def _img_touch(model):
    if printer_list is None:
        return False
    try:
        return bool(printer_list.get_printer_is_img_touch(model))
    except Exception:
        return False


def _total_print_time(slot, timeout=0.5):
    # Matches stock machine.py's /server/history/totals conversion to minutes.
    url = "http://127.0.0.1:%d/server/history/totals" % MP.port_for(slot)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            doc = json.loads(r.read().decode("utf-8", "replace"))
        return int((doc.get("result") or {}).get("job_totals", {}).get("total_time", 0) / 60)
    except Exception:
        return 0


def build_multi_printer_info(udisk=None, dev_root=None):
    """Equivalent of stock Moonraker's /machine/multi_machine result."""
    udisk = udisk or UDISK
    dev_root = dev_root or DEV_ROOT
    registry = MP.read_registry(udisk)
    ip = get_host_ip()
    rows = []
    for slot in MP.SLOTS:
        if slot not in registry:
            continue
        reg = registry[slot]
        cinfo = MP.read_config_info(MP.slot_dir(slot, udisk) / "printer.cfg")
        state = MP.evaluate_slot(slot, udisk, registry, timeout=0.7, dev_root=dev_root)
        model = cinfo.get("model") or "unknown"
        rows.append({
            "printer_id": slot,
            "machine_name": reg.get("name") or "unknown",
            "total_print_time": _total_print_time(slot),
            "touch_status": cinfo.get("bltouch_z_offset") is not None,
            "machine_type": model,
            "ip": ip,
            "moonraker_port": MP.port_for(slot),
            "fluidd_port": 80 if slot == 1 else 8010 + slot,
            "mainsail_port": 8819,
            "printer_image_path": _image_path(model, ip),
            "status": state["status"],
            "is_img_touch": _img_touch(model),
            "status_reason": state.get("reason"),
        })
    if not rows:
        # Stock fallback when no printer_N.yaml exists: expose slot 1 from its
        # config, disconnected unless independently verified.
        cinfo = MP.read_config_info(MP.slot_dir(1, udisk) / "printer.cfg")
        model = cinfo.get("model") or "unknown"
        state = MP.evaluate_slot(1, udisk, registry, timeout=0.5, dev_root=dev_root)
        rows.append({
            "printer_id": 1, "machine_name": model, "total_print_time": 0,
            "touch_status": cinfo.get("bltouch_z_offset") is not None,
            "machine_type": model, "ip": ip, "moonraker_port": 7125,
            "fluidd_port": 80, "mainsail_port": 8819,
            "printer_image_path": _image_path(model, ip),
            "status": state["status"], "is_img_touch": _img_touch(model),
            "status_reason": state.get("reason"),
        })
    return {"multi_printer_info": rows}


def _uptime_string():
    try:
        seconds = int(float(Path("/proc/uptime").read_text().split()[0]))
    except Exception:
        seconds = 0
    days = seconds // 86400
    hours = (seconds // 3600) % 24
    minutes = (seconds // 60) % 60
    secs = seconds % 60
    if days > 0:
        return "%dd%dh%dm" % (days, hours, minutes)
    if hours > 0:
        return "%dh%dm" % (hours, minutes)
    if minutes > 0:
        return "%dm" % minutes
    return "%ds" % secs


def _minutes_hm(minutes):
    try:
        minutes = int(minutes)
    except Exception:
        return "00:00"
    if minutes <= 0:
        return "00:00"
    return "%02d:%02d" % (minutes // 60, minutes % 60)


def _simple_yaml(path):
    try:
        return MP._parse_flat_yaml(Path(path).read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return {}


def _model_from_first_line(path):
    try:
        for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            if "!" in raw and raw.strip().startswith("#"):
                return raw.split("!", 1)[1].strip()
            if raw.strip() and not raw.strip().startswith("#"):
                break
    except Exception:
        pass
    return "unknown"


def _printer_size(path):
    try:
        for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            if "printer_size" in raw and ":" in raw:
                return raw.split(":", 1)[1].strip()
    except Exception:
        pass
    return ""


def _local_used_size(path="/mnt/UDISK"):
    try:
        used = shutil.disk_usage(path).used
    except Exception:
        return "0M"
    mib = used / (1024.0 * 1024.0)
    if mib > 1024:
        return "%.1fG" % (mib / 1024.0)
    if mib <= 0:
        return "0M"
    return "%.1fM" % mib


def _mac_addr(name):
    try:
        return Path("/sys/class/net/%s/address" % name).read_text().strip().upper()
    except Exception:
        return ""


def _fw_version():
    try:
        out = subprocess.check_output(["fw_printenv", "-n", "swu_version"],
                                      stderr=subprocess.DEVNULL, timeout=3)
        value = out.decode("utf-8", "replace").strip()
        if value:
            return "V" + value
    except Exception:
        pass
    try:
        rel = Path("/etc/sonicpad-release").read_text(encoding="utf-8", errors="replace")
        m = re.search(r"^rootfs=(.+)$", rel, re.M)
        if m:
            return "V" + re.sub(r"-(?:rc\d+|beta).*$", "", m.group(1).strip())
    except Exception:
        pass
    return "unknown"


def _compile_time():
    try:
        line = Path("/etc/openwrt_release").read_text(encoding="utf-8", errors="replace")
        for raw in line.splitlines():
            if raw.startswith("DISTRIB_ID="):
                value = raw.split("=", 1)[1].strip().strip("'\"")
                stamp = value.split(".")[-2]
                if len(stamp) == 8 and stamp.isdigit():
                    return stamp[0:4] + " " + stamp[4:6] + " " + stamp[6:8]
    except Exception:
        pass
    return "-"


def _chip_type(path):
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        for i, raw in enumerate(lines):
            if "with a" in raw:
                # Stock code joins the "select the" line's last token.
                for nxt in lines[i + 1:i + 6]:
                    if "select the" in nxt:
                        token = nxt.strip().split()[-1]
                        if token in ("STM32F103", "STM32F401"):
                            return token
                token = raw.strip().split()[-1]
                if token in ("STM32F103", "STM32F401"):
                    return token
    except Exception:
        pass
    return ""


def build_machine_info(udisk=None, rootfs="/"):
    """Equivalent of stock Moonraker's /machine/get_machine_info result."""
    udisk = udisk or UDISK
    try:
        default_id = MP.read_default_printer(udisk) or 1
        cfg_path = MP.slot_dir(default_id, udisk) / "printer.cfg"
        printer_type = _model_from_first_line(cfg_path)
        printer_name = "unknown"
        if default_id != 1:
            reg = MP.read_registry(udisk).get(default_id) or {}
            printer_name = reg.get("name") or "unknown"
        total = _simple_yaml(Path(udisk) / ".crealityprint/total_time.yaml")
        total_minutes = total.get("total_time", 0)
        try:
            total_minutes = int(float(total_minutes))
        except Exception:
            total_minutes = 0
        cmdline = ""
        try:
            cmdline = Path("/proc/cmdline").read_text(encoding="utf-8", errors="replace")
        except Exception:
            pass
        serial_number = "unknown"
        for token in cmdline.split():
            if token.startswith("dn=") and token.split("=", 1)[1]:
                serial_number = token.split("=", 1)[1]
                break
            if token.startswith("androidboot.serialno="):
                serial_number = token.split("=", 1)[1]
        machine_name = _simple_yaml(Path(udisk) / ".crealityprint/machine.yaml")
        if not machine_name:
            machine_name = {"machine_name": "Creality Sonic Pad"}
        return {
            "mac_addr_wifi": _mac_addr("wlan0"),
            "mac_addr": _mac_addr("eth0"),
            "machine_name": machine_name,
            "serial_number": serial_number,
            "use_time": _uptime_string(),
            "up_right_now_time_str": _minutes_hm(total_minutes),
            "local_size": _local_used_size(str(utils_udisk_path(udisk))) + "/8.0G",
            "machine_version": _fw_version(),
            "printer_type": printer_type,
            "machine_size": _printer_size(cfg_path),
            "printer_image_path": _image_path(printer_type),
            "complie_time": _compile_time(),
            "chip_type": _chip_type(cfg_path),
            "printer_name": printer_name,
            "shapre_calibrate_type": RELAX_MAP.get(printer_type, 2),
        }
    except Exception:
        logging.exception("phase3k get_machine_info failed")
        return {}


def utils_udisk_path(udisk):
    # The stock handler always reports the on-device /mnt/UDISK usage even when
    # the registry path is overridden in tests.
    return Path("/mnt/UDISK") if str(udisk) == "/mnt/UDISK" else Path(udisk)


def patch_machine_module(module):
    """Append Creality's original endpoints to upstream Moonraker Machine."""
    Machine = getattr(module, "Machine", None)
    if Machine is None or getattr(Machine, "_sonicpad_multiprinter_patched", False):
        return False

    def _multi_machine(self, web_request=None, **kwargs):
        # Registered on the server as a coroutine below.
        raise RuntimeError("sync handler must not be called")

    async def _handle_multi(self, web_request=None, **kwargs):
        return await asyncio.to_thread(build_multi_printer_info)

    async def _handle_machine_info(self, web_request=None, **kwargs):
        return await asyncio.to_thread(build_machine_info)

    orig_init = Machine.__init__

    def patched_init(self, config):
        orig_init(self, config)
        try:
            self.server.register_endpoint(
                "/machine/multi_machine", ["GET"], _handle_multi)
            self.server.register_endpoint(
                "/machine/get_machine_info", ["GET"], _handle_machine_info)
            logging.info("phase3k: Creality multi-printer Moonraker endpoints restored")
        except Exception:
            logging.exception("phase3k: failed to register Creality machine endpoints")

    Machine.__init__ = patched_init
    Machine._sonicpad_multiprinter_patched = True
    return True


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("multi", "machine"))
    args = ap.parse_args()
    print(json.dumps(build_multi_printer_info() if args.command == "multi"
                     else build_machine_info(), indent=2, sort_keys=True))
