#!/usr/bin/env python3
"""Isolated lab compatibility backend for non-firmware endpoints.

The original frontend calls several /settings and /files methods that in the
vendor OS are served by the compiled Django/Cython backend. In this isolated
x86 lab the firmware endpoints are served by the real local MCU builder and the
remaining UI bootstrap/status endpoints are served by this small mock. It keeps
the response shapes the original UI expects; it does not emulate Klipper or the
printer. No network or device access.
"""
import argparse
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

EXPORT_ROOT = os.environ.get("SP2B_EXPORT_ROOT", "/mnt/exUDISK")
SERIAL = os.environ.get("SP2B_SERIAL", "SP2B-SIM-0001")


def ok(data=None, msg="success"):
    return {"code": "0000", "msg": msg, "data": data}


def machine_info():
    return {
        "serial_number": SERIAL,
        "machine_name": "Ender-3 S1 Plus (simulated)",
        "machine_type": "Ender-3 S1 Plus",
        "printer_type": "Ender-3 S1 Plus",
        "printer_size": "300x300x300",
        "model": "Ender-3 S1 Plus",
        "version": "V1.11.04",
        "software_version": "V1.11.04",
        "firmware_version": "V1.11.04",
        "mac": "00:00:00:00:00:00",
        "ip": "127.0.0.1",
    }


def brain_info():
    return {
        "udisk": {"udisk_status": True, "sd_card_path": ""},
        "install_dict": {},
        "udisk_space_size": {
            "udisk_free_size": 4096.0,
            "video_use_size": 0.0,
            "exdisk_free_size": 4096.0,
        },
        "download_rate": {},
        "udisk_faq_update_dict": {
            "faq_update_status": False, "origin_cx_faq_path": "", "faq_deal_status": False
        },
        "z_offset": 0.0,
        "bltouch_status": True,
        "ai_msg": [],
        "ai_detect_switch": False,
        "ai_control_pause": False,
        "printer_status": [],
        "temperature_warning": {"temperature_warning1": {"warning": False, "printer_type": "Ender-3 S1"}},
        "feedback": {"trigger": False},
    }


def file_listing(path):
    """Return a minimal vendor-shaped directory listing for /mnt/exUDISK."""
    import os
    p = path or "/mnt/exUDISK"
    if p.startswith("/mnt/exUDISK"):
        local = os.path.join(EXPORT_ROOT, p[len("/mnt/exUDISK"):].lstrip("/"))
    else:
        local = p
    items = []
    try:
        for name in sorted(os.listdir(local)):
            if name.startswith("."):
                continue
            full = os.path.join(local, name)
            items.append({
                "dir_name": name,
                "origin": "/mnt/exUDISK/" + name if p == "/mnt/exUDISK" else p.rstrip("/") + "/" + name,
                "is_dir": os.path.isdir(full),
            })
    except Exception:
        items = []
    return items


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("[compat-backend] %s\n" % (fmt % args))

    def _send(self, obj, status=200):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()
        self.wfile.write(raw)

    def _params(self, method):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        body = None
        n = int(self.headers.get("Content-Length", "0") or "0")
        if n > 0:
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8"))
            except Exception:
                body = {}
        if isinstance(body, dict):
            p = body.get("params") if isinstance(body.get("params"), dict) else {}
            m = body.get("method") or (q.get("method", [""])[0])
            return m, p, q
        return q.get("method", [""])[0], {}, q

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch()

    def _dispatch(self):
        u = urlparse(self.path)
        path = u.path.rstrip("/")
        method, p, q = self._params("GET")
        if path == "/health":
            self._send({"status": "ok", "service": "sp2b-compat-backend"})
            return
        if path == "/settings/machine_info":
            # The original frontend asks the vendor backend for its public and
            # firmware-compile URL settings at boot. Point both at the local
            # lab services so the original STM32/non-STM32 branch logic stays
            # intact while no external service is contacted.
            if method == "get_server_url":
                self._send(ok({
                    "url": "http://127.0.0.1",
                    "port": 8000,
                    "klipper_complie_url": "http://klipper-dev.cxswyjy.com",
                    "klipper_complie_port": 8070,
                }))
            elif method == "get_machine_info":
                self._send(ok(machine_info()))
            elif method == "get_brain_info":
                self._send(ok(brain_info()))
            elif method == "get_first_boot_device_status":
                self._send(ok({"first_boot_device_status": False}))
            elif method == "get_machine_type_list":
                self._send(ok({"list": []}))
            elif method == "get_ai_switch":
                self._send(ok({"ai_detect_switch": False, "ai_control_pause": False,
                               "ai_cloud_switch": False, "confidence_threshold": 50,
                               "brightness_lower_limit_threshold": 0,
                               "brightness_upper_limit_threshold": 100,
                               "calibration_direction_threshold": 50}))
            elif method == "get_ai_brightness_detection":
                self._send(ok(50))
            elif method == "get_device_status":
                self._send(ok({"status": 0}))
            else:
                self._send(ok({}))
            return
        if path == "/settings/multimachine":
            if method == "get_current_printer":
                self._send(ok({"printer_id": 1, "machine_type": "Ender-3 S1 Plus",
                               "printer_image_path": "", "status": 0,
                               "moonraker_port": 7125}))
            elif method == "get_multi_printer_info":
                self._send(ok([]))
            else:
                self._send(ok({}))
            return
        if path == "/settings/material":
            if method == "get_default_material":
                self._send(ok({"list": [
                    {"custom": False, "id": "1", "name": "PLA", "materialDiameter": 0,
                     "heater_bed": {"temperature": 60}, "extruder": {"temperature": 200}},
                    {"custom": False, "id": "2", "name": "PETG", "materialDiameter": 0,
                     "heater_bed": {"temperature": 80}, "extruder": {"temperature": 235}},
                ]}))
            else:
                self._send(ok({}))
            return
        if path == "/settings/cam":
            self._send(ok([
                {"url": "http://127.0.0.1:8080/webcam/?action=stream", "exists": False,
                 "switch": False, "status": "closed", "name": "camera1", "cameraId": "1"},
                {"url": "http://127.0.0.1:8081/webcam2/?action=stream", "exists": False,
                 "switch": False, "status": "closed", "name": "camera2", "cameraId": "2"},
            ]))
            return
        if path == "/settings/screen_params":
            self._send(ok({"brightness_value": 100}))
            return
        if path == "/settings/ip" or path == "/settings/wifi":
            self._send(ok(None))
            return
        if path == "/settings/system_upgrade":
            self._send(ok({"version_no": "V1.11.04", "is_publish": 0, "is_must_upgrade": 0}))
            return
        if path == "/time_lapse/time_lapse":
            self._send(ok({
                "1": {"cameraId": "1", "name": "camera1", "auto_enable": False,
                      "enable_delay_photography": False, "position": 0, "frequency": 1,
                      "fps": "MP4-15", "usb": "1", "z_upraise": 1, "extruder": 3,
                      "extruder_speed": 40, "cur_support_resolution": [1080, 720],
                      "resolution": 1080},
                "2": {"cameraId": "2", "name": "camera2", "auto_enable": False,
                      "enable_delay_photography": False, "position": 0, "frequency": 1,
                      "fps": "MP4-15", "usb": "1", "z_upraise": 1, "extruder": 3,
                      "extruder_speed": 40, "cur_support_resolution": [1080, 720],
                      "resolution": 1080},
            }))
            return
        if path == "/control/command":
            if method == "get_voice_prompt_switch":
                self._send(ok({"switch": False, "style": 2}))
            elif method == "get_emergency_stop_config":
                self._send(ok({"secondary_confirmation": True}))
            elif method == "get_laser_print_model":
                self._send(ok({"laser_print_model": False}))
            else:
                self._send(ok({}))
            return
        if path == "/files":
            if method == "get_sdcard_dir_list":
                sd = p.get("sd_path") or q.get("sd_path", ["/mnt/exUDISK"])[0]
                entries = file_listing(sd)
                self._send(ok({"currentPage": 1, "current_page": 1,
                               "page_count": 1, "data": entries}))
            else:
                self._send(ok({"data": [], "currentPage": 1, "current_page": 1,
                               "page_count": 1}))
            return
        if path in ("/model/cxcloud", "/model"):
            self._send(ok({}))
            return
        if path.startswith("/settings/") or path.startswith("/control/") or path.startswith("/model/"):
            self._send(ok({}))
            return
        self._send({"code": "1004", "msg": "not found"}, status=404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8004)
    args = ap.parse_args()
    s = ThreadingHTTPServer((args.host, args.port), Handler)
    s.daemon_threads = True
    sys.stderr.write("sp2b compat backend on %s:%d\n" % (args.host, args.port))
    s.serve_forever()


if __name__ == "__main__":
    main()
