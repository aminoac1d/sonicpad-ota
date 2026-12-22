"""Unit tests for multi-printer safety state classification (fake HTTP only)."""
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import printer_state as ps


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        status = 200
        if self.path.startswith("/server/info"):
            body = {"result": {"moonraker_version": "v0.11.0+985c1d0",
                               "klippy_connected": self.server.connected,
                               "klippy_state": self.server.klippy_state}}
        elif self.path.startswith("/printer/objects/query"):
            if self.server.print_state is None:
                body = {"result": {"status": {}}}
            else:
                body = {"result": {"status": {"print_stats": {"state": self.server.print_state}}}}
        else:
            status, body = 404, {}
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class PrinterStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.udisk = Path(self.tmp.name) / "udisk"
        self.rootfs = Path(self.tmp.name) / "root"
        (self.rootfs / "etc/init.d").mkdir(parents=True)
        self.servers = {}
        for slot in (1, 2):
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            server.daemon_threads = True
            server.connected = True
            server.klippy_state = "ready"
            server.print_state = "standby"
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            self.servers[slot] = server
            suffix = "" if slot == 1 else str(slot)
            d = self.udisk / ("printer_config" + suffix)
            d.mkdir(parents=True)
            (d / "printer.cfg").write_text("[mcu]\n")
            (d / "moonraker.conf").write_text(
                "[server]\nhost: 127.0.0.1\nport: %d\nklippy_uds_address: %s\n" %
                (server.server_address[1], "/tmp/klippy_uds" + ("" if slot == 1 else suffix)))
        for slot in (3, 4):
            suffix = str(slot)
            d = self.udisk / ("printer_config" + suffix)
            d.mkdir(parents=True)
            (d / "moonraker.conf").write_text("[server]\nport: 9\n")
        # Patch the module to use the temp userdata and avoid the real /proc check.
        self.orig_userdata, self.orig_stock = ps.USERDATA, ps.STOCK_CONFIG
        ps.USERDATA = self.udisk
        ps.STOCK_CONFIG = Path(self.tmp.name) / "stock"
        self.addCleanup(self._restore)
        self.orig_klipper = ps.klipper_process_count
        ps.klipper_process_count = lambda uds: 1 if uds in ("/tmp/klippy_uds", "/tmp/klippy_uds2") else 0
        self.addCleanup(lambda: setattr(ps, "klipper_process_count", self.orig_klipper))

    def _restore(self):
        ps.USERDATA, ps.STOCK_CONFIG = self.orig_userdata, self.orig_stock

    def _state(self, slot, **changes):
        server = self.servers[slot]
        for k, v in changes.items():
            setattr(server, k, v)

    def test_all_idle_configured_and_unused(self):
        result = ps.inspect_all()
        self.assertEqual(result["configured_slots"], [1, 2])
        self.assertEqual(result["unused_slots"], [3, 4])
        self.assertEqual(result["busy_slots"], [])
        self.assertTrue(result["safe_to_restart"])

    def test_busy_on_second_slot_blocks(self):
        self._state(2, print_state="paused")
        result = ps.inspect_all()
        self.assertEqual(result["busy_slots"], [2])
        self.assertFalse(result["safe_to_restart"])

    def test_missing_print_stats_is_unknown(self):
        self._state(1, print_state=None)
        result = ps.inspect_all()
        self.assertIn(1, result["unknown_slots"])
        self.assertFalse(result["safe_to_restart"])

    def test_klipper_disconnected_is_unknown_or_failed(self):
        self._state(1, connected=False, print_state="standby")
        result = ps.inspect_all()
        self.assertFalse(result["safe_to_restart"])

    def test_slot_service_names_use_dots(self):
        self.assertEqual(ps.slot_info(1)["klipper_service"], "klipper_service")
        self.assertEqual(ps.slot_info(2)["klipper_service"], "klipper_service.2")
        self.assertEqual(ps.slot_info(4)["moonraker_service"], "moonraker_service.4")
        rcd = self.rootfs / "etc/rc.d"
        rcd.mkdir(parents=True)
        (rcd / "S55klipper_service.2").symlink_to("../init.d/klipper_service.2")
        (rcd / "S55moonraker_service.2").symlink_to("../init.d/moonraker_service.2")
        self.assertTrue(ps.service_enabled(2, self.rootfs))
        self.assertFalse(ps.service_enabled(3, self.rootfs))
        # Removing the rc.d links must disable the slot (rc.d is authoritative).
        (rcd / "S55klipper_service.2").unlink()
        (rcd / "S55moonraker_service.2").unlink()
        self.assertFalse(ps.service_enabled(2, self.rootfs))

    def test_unreachable_configured_slot_is_not_unused(self):
        server = self.servers[2]
        server.shutdown()
        server.server_close()
        # Simulate that no Klipper process/UDS survives for the dead slot.
        old = ps.klipper_process_count
        ps.klipper_process_count = lambda uds: 0
        old_uds = ps.uds_exists
        ps.uds_exists = lambda uds: False
        try:
            result = ps.inspect_all()
        finally:
            ps.klipper_process_count = old
            ps.uds_exists = old_uds
        self.assertIn(2, result["failed_slots"])
        self.assertNotIn(2, result["unused_slots"])
        self.assertEqual(result["unused_slots"], [3, 4])


if __name__ == "__main__":
    unittest.main()
