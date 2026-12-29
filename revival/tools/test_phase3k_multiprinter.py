"""Regression tests for native multi-printer state/discovery/batch safety."""
import asyncio
import importlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import phase3k_multiprinter as MP  # noqa: E402
import phase3k_moonraker_compat as MRC  # noqa: E402
import phase3k_multiprinter_hotfix as HOT  # noqa: E402

ORIGINAL_PORT_FOR = MP.port_for


class FakeSlotServer(object):
    """Tiny local Moonraker-like HTTP server for one slot."""

    def __init__(self, port, slot, config_file):
        self.port = port
        self.slot = slot
        self.config_file = str(config_file)
        self.connected = True
        self.klippy_state = "ready"
        self.klipper_state = "ready"
        self.state_message = "Printer is ready"
        self.print_state = "standby"
        self.total_seconds = 0
        self.mcu_version = "v0.14.0-test"
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.requests.append(self.path)
                status, body = 200, None
                if self.path == "/server/info":
                    body = {"result": {
                        "klippy_connected": outer.connected,
                        "klippy_state": outer.klippy_state if outer.connected else "disconnected",
                        "websocket_count": 0}}
                elif self.path == "/printer/info":
                    if not outer.connected:
                        status, body = 404, {"error": {"message": "Not Found"}}
                    else:
                        body = {"result": {
                            "state": outer.klipper_state,
                            "state_message": outer.state_message,
                            "config_file": outer.config_file,
                            "software_version": "v0.14.0-test",
                            "process_id": 1000 + outer.slot}}
                elif self.path == "/printer/objects/query?print_stats":
                    body = {"result": {"status": {"print_stats": {
                        "state": outer.print_state, "filename": ""}}}}
                elif self.path == "/printer/objects/query?mcu":
                    body = {"result": {"status": {"mcu": {
                        "mcu_version": outer.mcu_version}}}}
                elif self.path == "/server/history/totals":
                    body = {"result": {"job_totals": {
                        "total_time": outer.total_seconds}}}
                else:
                    status, body = 404, {"error": {"message": "Not Found"}}
                data = json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.httpd.daemon_threads = True
        self.httpd.slot_server = self
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def find_base_port():
    for base in range(22100, 22250, 8):
        socks = []
        ok = True
        for slot in (1, 2, 3, 4):
            import socket
            s = socket.socket()
            try:
                s.bind(("127.0.0.1", base + slot))
                socks.append(s)
            except OSError:
                s.close()
                ok = False
                break
        for s in socks:
            s.close()
        if ok:
            return base
    raise RuntimeError("no free port block")


class MultiPrinterFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_port = find_base_port()
        cls.orig_port_for = MP.port_for
        MP.port_for = staticmethod(lambda slot: cls.base_port + int(slot))

    @classmethod
    def tearDownClass(cls):
        MP.port_for = staticmethod(cls.orig_port_for)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="mp-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.udisk = self.root / "udisk"
        self.creality = self.udisk / ".crealityprint"
        self.creality.mkdir(parents=True)
        self.dev_root = self.root / "dev"
        self.dev_root.mkdir()
        self.servers = {}
        for slot in (1, 2, 3, 4):
            self.servers[slot] = FakeSlotServer(
                self.base_port + slot, slot, self.slot_dir(slot) / "printer.cfg")
            self.addCleanup(self.servers[slot].close)

    def slot_dir(self, slot):
        return MP.slot_dir(slot, self.udisk)

    def register(self, slot, name="Ender-3 S1 Plus", serial_slot=None):
        d = self.slot_dir(slot)
        d.mkdir(parents=True, exist_ok=True)
        (self.creality / ("printer_%d.yaml" % slot)).write_text(
            "name: %s\ntotal_print_time: 0\n" % name, "utf-8")
        expected = MP.serial_link_for(serial_slot if serial_slot is not None else slot,
                                      self.dev_root)
        (d / "printer.cfg").write_text(
            "# !%s\n[bltouch]\nz_offset: 0.0\n[mcu]\nserial: %s\nrestart_method: command\n"
            % (name, expected), "utf-8")

    def add_tty(self, slot, tty_name=None, same_tty=None, create_link=True):
        tty_name = tty_name or ("ttyUSB%d" % (slot - 1))
        if same_tty:
            tty = same_tty
        else:
            tty = self.dev_root / tty_name
            tty.write_bytes(b"tty")
        if create_link:
            link = self.dev_root / ("usb_serial_%d" % slot)
            if os.path.lexists(str(link)):
                link.unlink()
            os.symlink(tty.name if tty.parent == self.dev_root else str(tty), str(link))
        return tty

    def sync(self, initial_zero=False):
        return MP.sync_status_files(self.udisk, initial_zero=initial_zero,
                                    state_dir=self.udisk / "sonicpad/state",
                                    dev_root=self.dev_root)

    def stat(self, slot):
        p = self.creality / ("printer%d_stat" % slot)
        return p.read_text().strip() if p.exists() else None


class RegistryStatusTests(MultiPrinterFixture):
    def test_port_and_serial_mapping_is_native_usb1_to_4(self):
        self.assertEqual([ORIGINAL_PORT_FOR(s) for s in (1, 2, 3, 4)],
                         [7125, 7126, 7127, 7128])
        self.assertEqual([MP.serial_link_for(s) for s in (1, 2, 3, 4)],
                         ["/dev/serial/by-id/usb_serial_%d" % s for s in (1, 2, 3, 4)])

    def test_registered_offline_printer_stays_visible_but_disconnected(self):
        self.register(1)
        self.register(2)
        self.add_tty(1)
        self.servers[1].print_state = "standby"
        self.servers[2].klippy_state = "error"
        self.servers[2].klipper_state = "error"
        self.servers[2].state_message = "mcu 'mcu': Unable to connect\nError configuring printer"
        res = self.sync()
        self.assertEqual(self.stat(1), "1")
        self.assertEqual(self.stat(2), "0")
        self.assertEqual(res["slots"]["1"]["status"], 1)
        self.assertEqual(res["slots"]["2"]["status"], 0)
        self.assertTrue("USB serial link is absent" in res["slots"]["2"]["reason"] or
                        "Unable to connect" in res["slots"]["2"]["reason"])
        # Registry visibility comes from printer_N.yaml, independent of state.
        reg = MP.read_registry(self.udisk)
        self.assertEqual(sorted(reg), [1, 2])
        self.assertEqual(reg[2]["name"], "Ender-3 S1 Plus")

    def test_unregistered_slots_have_no_ghost_status(self):
        self.register(1)
        self.add_tty(1)
        (self.creality / "printer4_stat").write_text("1")
        res = self.sync()
        self.assertEqual(self.stat(1), "1")
        self.assertIsNone(self.stat(4))
        self.assertTrue(res["slots"]["4"]["removed_stale_file"])

    def test_status_transitions_disconnect_reconnect_printing_paused(self):
        self.register(1)
        self.register(2)
        self.add_tty(1)
        # Boot initialization matches original Klipper's initial 0 write.
        self.sync(initial_zero=True)
        self.assertEqual(self.stat(1), "0")
        self.assertEqual(self.stat(2), "0")
        # Ready/idle after boot.
        self.sync()
        self.assertEqual(self.stat(1), "1")
        self.assertEqual(self.stat(2), "0")
        # Printing -> 2; paused remains 2 (stock only changes at start/end).
        self.servers[1].print_state = "printing"
        self.sync()
        self.assertEqual(self.stat(1), "2")
        self.servers[1].print_state = "paused"
        self.sync()
        self.assertEqual(self.stat(1), "2")
        self.servers[1].print_state = "complete"
        self.sync()
        self.assertEqual(self.stat(1), "1")
        # USB disconnect: Klipper leaves ready state/connection.
        self.servers[1].connected = False
        self.servers[1].klippy_state = "disconnected"
        self.sync()
        self.assertEqual(self.stat(1), "0")
        # Klipper error state -> 0.
        self.servers[1].connected = True
        self.servers[1].klipper_state = "error"
        self.servers[1].state_message = "MCU shutdown"
        self.sync()
        self.assertEqual(self.stat(1), "0")
        # Reconnect / restart back to ready idle -> 1.
        self.servers[1].klipper_state = "ready"
        self.servers[1].state_message = "Printer is ready"
        self.servers[1].print_state = "standby"
        self.sync()
        self.assertEqual(self.stat(1), "1")
        log = (self.udisk / "sonicpad/state/multiprinter-status.log").read_text()
        self.assertIn('"status": 2', log)
        self.assertIn('"status": 0', log)

    def test_registered_disconnected_link_never_reported_idle(self):
        self.register(2)  # expects usb_serial_2, no link created
        self.servers[2].print_state = "standby"
        self.sync()
        self.assertEqual(self.stat(2), "0")
        info = MP.evaluate_slot(2, self.udisk, dev_root=self.dev_root)
        self.assertEqual(info["status"], 0)
        self.assertIn("USB serial link is absent", info["reason"])

    def test_wrong_port_or_config_mapping_not_reported_connected(self):
        self.register(1)
        self.register(2)
        self.add_tty(1)
        self.add_tty(2)
        self.servers[2].config_file = str(self.slot_dir(1) / "printer.cfg")
        self.sync()
        self.assertEqual(self.stat(1), "1")
        self.assertEqual(self.stat(2), "0")
        info = MP.evaluate_slot(2, self.udisk, dev_root=self.dev_root)
        self.assertIn("not serving this slot's config", info["reason"])

    def test_serial_mismatch_and_duplicate_tty_are_not_batch_targets(self):
        self.register(1)
        self.register(2, serial_slot=1)  # wrong: USB2 slot claims USB1
        self.add_tty(1)
        self.sync()
        self.assertEqual(self.stat(1), "1")
        self.assertEqual(self.stat(2), "0")
        res = MP.check_multi_print([1, 2], udisk=self.udisk, dev_root=self.dev_root)
        self.assertFalse(res["ok"])
        self.assertTrue(any(b["printer_id"] == 2 for b in res["bad_printers"]))
        # Now give slot 2 the right serial but make both links resolve to the same tty.
        self.register(2)
        self.add_tty(1)
        self.add_tty(2, create_link=False)
        link2 = self.dev_root / "usb_serial_2"
        if os.path.lexists(str(link2)):
            link2.unlink()
        os.symlink("ttyUSB0", str(link2))
        self.servers[1].print_state = "standby"
        self.servers[2].print_state = "standby"
        self.sync()
        self.assertEqual(self.stat(1), "1")
        self.assertEqual(self.stat(2), "1")
        res = MP.check_multi_print([1, 2], udisk=self.udisk, dev_root=self.dev_root)
        self.assertFalse(res["ok"])
        self.assertIn("same MCU tty", res["reason"])
        self.assertIn("same MCU tty", res["bad_printers"][0]["reason"])

    def test_machine_info_does_not_claim_unmapped_or_offline_printer_ready(self):
        self.register(1)
        self.register(2)
        self.add_tty(1)
        self.servers[2].klipper_state = "error"
        self.sync()
        rows = MRC.build_multi_printer_info(self.udisk, self.dev_root)["multi_printer_info"]
        self.assertEqual([r["printer_id"] for r in rows], [1, 2])
        self.assertEqual([r["status"] for r in rows], [1, 0])
        for row in rows:
            for key in ("printer_id", "machine_name", "total_print_time",
                        "touch_status", "machine_type", "ip", "moonraker_port",
                        "fluidd_port", "mainsail_port", "printer_image_path",
                        "status", "is_img_touch"):
                self.assertIn(key, row)
            self.assertEqual(row["moonraker_port"], MP.port_for(row["printer_id"]))
            self.assertTrue(row["printer_image_path"].endswith("Ender-3S1Plus.png"))
            self.assertTrue(row["touch_status"])
        # The shape Fluidd consumes.
        self.assertIsInstance(rows, list)
        self.assertEqual(rows[0]["machine_name"], "Ender-3 S1 Plus")

    def test_machine_info_endpoint_payload(self):
        self.register(1)
        (self.creality / "default_printer.yaml").write_text("1\n...\n")
        (self.creality / "machine.yaml").write_text("machine_name: Creality Sonic Pad\n")
        (self.creality / "total_time.yaml").write_text("total_time: 125\n")
        data = MRC.build_machine_info(self.udisk)
        for key in ("mac_addr_wifi", "mac_addr", "machine_name", "serial_number",
                    "use_time", "up_right_now_time_str", "local_size",
                    "machine_version", "printer_type", "machine_size",
                    "printer_image_path", "complie_time", "chip_type",
                    "printer_name", "shapre_calibrate_type"):
            self.assertIn(key, data)
        self.assertEqual(data["printer_type"], "Ender-3 S1 Plus")
        self.assertEqual(data["up_right_now_time_str"], "02:05")
        self.assertEqual(data["shapre_calibrate_type"], 0)
        self.assertIn("klipper-brain_printer_config/png/", data["printer_image_path"])


class BatchGuardTests(MultiPrinterFixture):
    def _make_guard(self, udisk):
        class FakeResp(object):
            def __init__(self, payload):
                self.payload = payload
                self.content = json.dumps(payload).encode("utf-8")
        class FakeJsonResponse(object):
            def __init__(self, payload):
                self.payload = payload
        fake_http = types.ModuleType("django.http")
        fake_http.JsonResponse = FakeJsonResponse
        fake_http.HttpResponse = FakeJsonResponse
        fake_django = types.ModuleType("django")
        fake_django.http = fake_http
        mw = MP.SonicPadMultiPrinterSafetyMiddleware.__new__(
            MP.SonicPadMultiPrinterSafetyMiddleware)
        mw.udisk = str(udisk)
        mw.dev_root = str(self.dev_root)
        mw.get_response = lambda req: FakeResp({"code": "0000", "msg": "success"})
        return mw, types, fake_django, fake_http, FakeResp, FakeJsonResponse

    def _req(self, printer_ids, file_path="bench.gcode", method="multi_print"):
        class Req(object):
            pass
        r = Req()
        r.method = "POST"
        r.path = "/settings/multimachine/"
        r.body = json.dumps({"method": method, "params": {
            "file_path": file_path, "printer_ids": printer_ids}}).encode("utf-8")
        return r

    def test_check_multi_print_rejects_offline_and_mixed_targets(self):
        self.register(1)
        self.register(2)
        self.add_tty(1)
        self.servers[1].print_state = "standby"
        self.servers[2].klipper_state = "error"
        self.servers[2].klipper_state_message = "Unable to connect"
        self.sync()
        good = MP.check_multi_print([1], "bench.gcode", self.udisk, dev_root=self.dev_root)
        self.assertTrue(good["ok"], good)
        self.assertEqual(good["bad_printers"], [])
        bad = MP.check_multi_print([2], "bench.gcode", self.udisk, dev_root=self.dev_root)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["bad_printers"][0]["printer_id"], 2)
        mixed = MP.check_multi_print([1, 2], "bench.gcode", self.udisk, dev_root=self.dev_root)
        self.assertFalse(mixed["ok"])
        self.assertEqual([b["printer_id"] for b in mixed["bad_printers"]], [2])
        for ids in ([], [0], [5], [1, 1], ["x"], [True]):
            self.assertFalse(MP.check_multi_print(ids, "bench.gcode", self.udisk,
                                                  dev_root=self.dev_root)["ok"], ids)
        # Registered but printing/paused printer is not an idle batch target.
        self.servers[1].print_state = "printing"
        self.sync()
        self.assertEqual(self.stat(1), "2")
        self.assertFalse(MP.check_multi_print([1], "bench.gcode", self.udisk,
                                              dev_root=self.dev_root)["ok"])

    def test_middleware_blocks_offline_batch_before_vendor_and_allows_verified_idle(self):
        self.register(1)
        self.register(2)
        self.add_tty(1)
        self.servers[1].print_state = "standby"
        self.servers[2].klipper_state = "error"
        self.sync()
        mw, _types, fake_django, fake_http, FakeResp, FakeJsonResponse = self._make_guard(self.udisk)
        calls = []
        mw.get_response = lambda req: calls.append(req) or FakeResp({"code": "0000"})
        with mock.patch.dict(sys.modules, {"django": fake_django, "django.http": fake_http}):
            resp = mw(self._req([2]))
            self.assertIsInstance(resp, FakeJsonResponse)
            self.assertEqual(resp.payload["code"], "4331")
            self.assertEqual(calls, [])
            state = json.loads((self.udisk / "sonicpad/state/multiprinter-batch-last.json").read_text())
            self.assertFalse(state["vendor_called"])
            # Mixed list is also rejected whole; never a partial vendor call.
            resp = mw(self._req([1, 2]))
            self.assertEqual(resp.payload["code"], "4331")
            self.assertEqual(calls, [])
            # An independently verified ready/idle target reaches the original
            # vendor handler and returns its response unchanged.
            resp = mw(self._req([1]))
            self.assertIsInstance(resp, FakeResp)
            self.assertEqual(resp.payload["code"], "0000")
            self.assertEqual(len(calls), 1)
            state = json.loads((self.udisk / "sonicpad/state/multiprinter-batch-last.json").read_text())
            self.assertTrue(state["vendor_called"])
            # Non-multi_print settings calls pass through untouched.
            resp = mw(self._req([2], method="get_multi_printer_info"))
            self.assertIsInstance(resp, FakeResp)
            self.assertEqual(len(calls), 2)

    def test_middleware_blocks_when_status_file_stale_but_target_offline(self):
        # Simulate the original bug: stale printer2_stat=1, Klipper error.
        self.register(1)
        self.register(2)
        self.add_tty(1)
        self.servers[2].klipper_state = "error"
        self.sync()
        (self.creality / "printer2_stat").write_text("1")
        mw, _types, fake_django, fake_http, FakeResp, FakeJsonResponse = self._make_guard(self.udisk)
        calls = []
        mw.get_response = lambda req: calls.append(req) or FakeResp({"code": "0000"})
        with mock.patch.dict(sys.modules, {"django": fake_django, "django.http": fake_http}):
            resp = mw(self._req([2]))
        self.assertEqual(resp.payload["code"], "4331")
        self.assertEqual(calls, [])


class MoonrakerPatchTests(unittest.TestCase):
    def test_patch_machine_module_registers_original_endpoints(self):
        class FakeServer(object):
            def __init__(self):
                self.endpoints = {}
            def register_endpoint(self, path, methods, cb, **kwargs):
                self.endpoints[path] = (methods, cb)
        class FakeMachine(object):
            def __init__(self, config):
                self.server = FakeServer()
        mod = types.SimpleNamespace(Machine=FakeMachine)
        self.assertTrue(MRC.patch_machine_module(mod))
        self.assertFalse(MRC.patch_machine_module(mod))
        machine = FakeMachine(None)
        self.assertIn("/machine/multi_machine", machine.server.endpoints)
        self.assertIn("/machine/get_machine_info", machine.server.endpoints)
        self.assertEqual(machine.server.endpoints["/machine/multi_machine"][0], ["GET"])
        cb = machine.server.endpoints["/machine/multi_machine"][1]
        with mock.patch.object(MRC, "build_multi_printer_info",
                               return_value={"multi_printer_info": [{"printer_id": 1}]}):
            out = asyncio.run(cb(None))
        self.assertEqual(out, {"multi_printer_info": [{"printer_id": 1}]})

    def test_sitecustomize_import_hook_patches_fake_machine_package(self):
        with tempfile.TemporaryDirectory(prefix="sc-") as tmp:
            tmp = Path(tmp)
            pkg = tmp / "moonraker" / "components"
            pkg.mkdir(parents=True)
            (tmp / "moonraker" / "__init__.py").write_text("")
            (pkg / "__init__.py").write_text("")
            (pkg / "machine.py").write_text(
                "class Machine:\n"
                "    def __init__(self, config):\n"
                "        self.server = config\n"
            )
            old_path = list(sys.path)
            old_modules = {k: sys.modules.pop(k) for k in list(sys.modules)
                           if k == "moonraker" or k.startswith("moonraker.")}
            old_finders = list(sys.meta_path)
            old_state = os.environ.get("SONICPAD_MULTIPRINTER_STATE")
            os.environ["SONICPAD_MULTIPRINTER_STATE"] = str(tmp / "state")
            sys.path.insert(0, str(tmp))
            try:
                spec = importlib.util.spec_from_file_location(
                    "phase3k_test_sitecustomize",
                    str(HERE / "phase3k_moonraker_sitecustomize.py"))
                sc = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(sc)
                machine_mod = importlib.import_module("moonraker.components.machine")
                self.assertTrue(getattr(machine_mod.Machine, "_sonicpad_multiprinter_patched", False))
                self.assertTrue((tmp / "state" / "moonraker-compat.log").is_file())
            finally:
                for k in list(sys.modules):
                    if k == "moonraker" or k.startswith("moonraker."):
                        sys.modules.pop(k, None)
                sys.modules.update(old_modules)
                sys.meta_path[:] = old_finders
                sys.path[:] = old_path
                if old_state is None:
                    os.environ.pop("SONICPAD_MULTIPRINTER_STATE", None)
                else:
                    os.environ["SONICPAD_MULTIPRINTER_STATE"] = old_state


class HotfixTests(unittest.TestCase):
    def test_patch_moonraker_init_prefixes_pythonpath_idempotently(self):
        text = "#!/bin/sh\nPYTHONPATH=$CURRENT/site/guard:$CURRENT/site/moonraker:$CURRENT/moonraker\n"
        patched, changed = HOT.patch_moonraker_init(text)
        self.assertTrue(changed)
        self.assertIn("PYTHONPATH=/usr/lib/sonicpad/moonraker_compat:$CURRENT/site/guard:", patched)
        again, changed2 = HOT.patch_moonraker_init(patched)
        self.assertFalse(changed2)
        self.assertEqual(again, patched)
        with self.assertRaises(ValueError):
            HOT.patch_moonraker_init("#!/bin/sh\nno pythonpath here\n")

    def _fake_root(self, root):
        (root / "etc/init.d").mkdir(parents=True)
        for rel in HOT.MOONRAKER_INITS:
            (root / rel).write_text(
                "#!/bin/sh\nPYTHONPATH=$CURRENT/site/guard:$CURRENT/site/moonraker:$CURRENT/moonraker\n",
                "utf-8")
            (root / rel).chmod(0o755)
        (root / "usr/share/klipper-brain/CrealityPrint").mkdir(parents=True)
        (root / HOT.MANAGE_REL).write_text("#!/usr/bin/env python\nprint('orig')\n", "utf-8")

    def _stage(self, root):
        stage = root / "stage"
        stage.mkdir()
        for src, name in (
            (HERE / "phase3k_multiprinter.py", "phase3k_multiprinter.py"),
            (HERE / "phase3k_moonraker_compat.py", "phase3k_moonraker_compat.py"),
            (HERE / "phase3m2_moonraker_compat.py", "phase3m2_moonraker_compat.py"),
            (HERE / "phase3k_printer_list.py", "phase3k_printer_list.py"),
            (HERE / "phase3k_moonraker_sitecustomize.py", "phase3k_moonraker_sitecustomize.py"),
        ):
            shutil.copy2(src, stage / name)
        return stage

    def test_apply_verify_rollback_without_overlay_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            self._fake_root(root)
            stage = self._stage(root)
            orig = {rel: (root / rel).read_bytes() for rel in HOT.MOONRAKER_INITS}
            orig_manage = (root / HOT.MANAGE_REL).read_bytes()
            result = HOT.apply(root, stage, backup_root=Path(tmp) / "backup",
                               refresh_overlay=False)
            self.assertTrue(result["ok"], result)
            self.assertTrue(result["verify"]["ok"], result["verify"])
            for rel in HOT.MOONRAKER_INITS:
                text = (root / rel).read_text()
                self.assertEqual(text.count("/usr/lib/sonicpad/moonraker_compat"), 1)
            self.assertIn("SonicPadMultiPrinterSafetyMiddleware", (root / HOT.MANAGE_REL).read_text())
            self.assertTrue((root / HOT.MULTIPRINTER_REL).is_file())
            rcd = root / HOT.RCD_REL
            self.assertTrue(rcd.is_symlink())
            self.assertEqual(os.readlink(str(rcd)), HOT.RCD_TARGET)
            self.assertTrue(os.access(str(root / HOT.INIT_REL), os.X_OK))
            self.assertTrue(HOT.rollback(root, Path(tmp) / "backup")["ok"])
            for rel in HOT.MOONRAKER_INITS:
                self.assertEqual((root / rel).read_bytes(), orig[rel])
            self.assertEqual((root / HOT.MANAGE_REL).read_bytes(), orig_manage)
            self.assertFalse((root / HOT.MULTIPRINTER_REL).exists())
            self.assertFalse((root / HOT.INIT_REL).exists())
            self.assertFalse(os.path.lexists(str(rcd)))

    def test_overlay_refresh_updates_manifest_payload_for_actual_upper(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root = tmp / "root"
            upper = tmp / "upper"
            self._fake_root(root)
            stage = self._stage(root)
            # Minimal overlay state: one fake managed file in upper with an old
            # manifest record, plus a stub migrator that records the call.
            rel = "usr/lib/sonicpad/health_supervisor.py"
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (upper / rel).parent.mkdir(parents=True, exist_ok=True)
            old = b"old health\n"
            new = b"new health with klipper_errors\n"
            (upper / rel).write_bytes(new)
            (root / rel).write_bytes(new)
            (root / "usr/lib/sonicpad/overlay-managed/current").mkdir(parents=True)
            manifest = {
                "schema": "sonicpad-overlay-managed/1", "created_utc": "x",
                "rootfs_version": "rc7", "runtime_version": "rc7",
                "payload_dir": HOT.OVERLAY_PAYLOAD_REL,
                "files": {rel: {
                    "canonical_bytes": len(old), "canonical_sha256": HOT.sha(old),
                    "desired_bytes": len(old), "desired_sha256": HOT.sha(old),
                    "mode": "0755", "guarded_slot_a": False,
                    "known_shadow_sha256": [HOT.sha(old)]}},
            }
            (root / HOT.OVERLAY_MANIFEST_REL).write_text(
                json.dumps(manifest, indent=2), "utf-8")
            (root / "usr/lib/sonicpad/overlay-managed/current" / rel).parent.mkdir(
                parents=True, exist_ok=True)
            (root / "usr/lib/sonicpad/overlay-managed/current" / rel).write_bytes(old)
            (root / "usr/lib/sonicpad/phase3h_overlay_migration.py").write_text(
                "CALLS=[]\n"
                "def apply(**kw):\n"
                "    CALLS.append(kw)\n"
                "    return {'ok': True, 'status': 'verified-no-changes', 'changed': 0}\n",
                "utf-8")
            result = HOT.apply(root, stage, backup_root=tmp / "backup",
                               refresh_overlay=True, upper=upper)
            self.assertTrue(result["ok"], result)
            self.assertTrue(result["overlay"]["apply"]["ok"])
            doc = json.loads((root / HOT.OVERLAY_MANIFEST_REL).read_text())
            rec = doc["files"][rel]
            self.assertEqual(rec["desired_sha256"], HOT.sha(new))
            self.assertEqual(rec["desired_bytes"], len(new))
            self.assertEqual(
                (root / "usr/lib/sonicpad/overlay-managed/current" / rel).read_bytes(), new)
            self.assertIn(HOT.sha(old), rec["known_shadow_sha256"])

    def test_build_time_install_rootfs_installs_and_verifies_all_components(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rootfs"
            self._fake_root(root)
            result = HOT.install_rootfs(root)
            self.assertTrue(result["ok"], result)
            self.assertTrue((root / HOT.MULTIPRINTER_REL).is_file())
            self.assertTrue((root / HOT.MOONRAKER_COMPAT_REL).is_file())
            self.assertTrue((root / HOT.MOONRAKER_M2_COMPAT_REL).is_file())
            self.assertTrue((root / HOT.MOONRAKER_SITECUSTOMIZE_REL).is_file())
            self.assertEqual((root / HOT.PRINTER_LIST_REL).read_bytes(),
                             (HERE / "phase3k_printer_list.py").read_bytes())
            self.assertTrue((root / HOT.RCD_REL).is_symlink())
            self.assertEqual(os.readlink(str(root / HOT.RCD_REL)), HOT.RCD_TARGET)
            for rel in HOT.MOONRAKER_INITS:
                self.assertEqual(
                    (root / rel).read_text("utf-8").count(HOT.PYTHONPATH_PREFIX), 1)
            # Idempotent build-time install.
            first = (root / HOT.MOONRAKER_INITS[0]).read_bytes()
            self.assertTrue(HOT.install_rootfs(root)["ok"])
            self.assertEqual((root / HOT.MOONRAKER_INITS[0]).read_bytes(), first)


if __name__ == "__main__":
    unittest.main()
