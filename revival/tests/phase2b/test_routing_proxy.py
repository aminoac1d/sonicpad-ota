#!/usr/bin/env python3
"""Offline test for the targeted get_server_url routing proxy."""
import json
import hashlib
import os
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from mcu_builder.routing_proxy import serve


class Upstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    calls = []

    def log_message(self, *a):
        pass

    def _handle(self):
        n = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(n) if n else b""
        Upstream.calls.append((self.command, self.path, body, self.headers.get("X-Test")))
        if "get_server_url" in self.path or b"get_server_url" in body:
            data = json.dumps({"code": "0000", "msg": "success", "data": {
                "url": "http://vendor", "port": 80,
                "klipper_complie_url": "http://remote.invalid", "klipper_complie_port": 8070}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "*")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            data = b'{"code":"0000","msg":"success","data":{"unchanged":true}}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "*")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    do_GET = _handle
    do_POST = _handle


class ProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.up = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        cls.up.daemon_threads = True
        cls.up_port = cls.up.server_address[1]
        threading.Thread(target=cls.up.serve_forever, daemon=True).start()
        cls.proxy = serve("127.0.0.1", 0, "http://127.0.0.1:%d" % cls.up_port,
                          "http://127.0.0.1", 8000)
        cls.port = cls.proxy.server_address[1]
        threading.Thread(target=cls.proxy.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.proxy.shutdown()
        cls.proxy.server_close()
        cls.up.shutdown()
        cls.up.server_close()

    def get(self, path):
        return json.load(urllib.request.urlopen(
            "http://127.0.0.1:%d%s" % (self.port, path), timeout=10))

    def post(self, path, body):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path),
                                     data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "X-Test": "kept"})
        return json.load(urllib.request.urlopen(req, timeout=10))

    def test_get_server_url_post_is_rewritten(self):
        r = self.post("/settings/machine_info/", {"method": "get_server_url"})
        self.assertEqual(r["code"], "0000")
        self.assertEqual(r["data"]["klipper_complie_url"], "http://127.0.0.1")
        self.assertEqual(r["data"]["klipper_complie_port"], 8000)
        self.assertEqual(r["data"]["port"], 80)
        self.assertEqual(r["data"]["url"], "http://vendor")
        self.assertEqual(r["data"]["mcu_builder_routing"], "same-origin-local-builder")
        self.assertIn(("POST", "/settings/machine_info/", b'{"method": "get_server_url"}', "kept"), Upstream.calls)

    def test_cors_headers_pass_through(self):
        req = urllib.request.Request("http://127.0.0.1:%d/settings/machine_info/?method=get_server_url" % self.port,
                                     headers={"Origin": "http://127.0.0.1:8000"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), "*")
            self.assertEqual(resp.headers.get("Access-Control-Allow-Headers"), "*")

    def test_other_methods_pass_through_unchanged(self):
        r = self.post("/settings/machine_info/", {"method": "get_machine_info"})
        self.assertEqual(r["data"], {"unchanged": True})
        g = self.get("/settings/machine_info/?method=get_brain_info")
        self.assertEqual(g["data"], {"unchanged": True})
        self.assertEqual(self.post("/control/command", {"method": "get_laser_print_model"})["data"],
                         {"unchanged": True})

    def test_get_query_rewrite(self):
        r = self.get("/settings/machine_info/?method=get_server_url")
        self.assertEqual(r["data"]["klipper_complie_url"], "http://127.0.0.1")

    def test_health_reports_bounded_worker_pool(self):
        r = self.get("/__sonicpad_health")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["workers"], 8)
        self.assertGreaterEqual(r["queue"], 0)

    def test_http11_keepalive_client_is_closed_after_response(self):
        """A keepalive client must not pin a pooled worker thread forever."""
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        s.sendall(
            b"GET /__sonicpad_health HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\nConnection: keep-alive\r\n\r\n")
        chunks = []
        while True:
            b = s.recv(65536)
            if not b:
                break
            chunks.append(b)
        s.close()
        raw = b"".join(chunks)
        self.assertIn(b"200 OK", raw[:100])
        self.assertIn(b"Connection: close", raw)
        self.assertIn(b'"workers": 8', raw)


class DynamicOriginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.up = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        cls.up.daemon_threads = True
        cls.up_port = cls.up.server_address[1]
        threading.Thread(target=cls.up.serve_forever, daemon=True).start()
        cls.proxy = serve("127.0.0.1", 0,
                          "http://127.0.0.1:%d" % cls.up_port,
                          "http://127.0.0.1", 80, dynamic_origin=True)
        cls.port = cls.proxy.server_address[1]
        threading.Thread(target=cls.proxy.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.proxy.shutdown()
        cls.proxy.server_close()
        cls.up.shutdown()
        cls.up.server_close()

    def test_dynamic_host_origin(self):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/settings/machine_info/?method=get_server_url",
                     headers={"Host": "sonicpad.test:80"})
        data = json.loads(conn.getresponse().read())
        conn.close()
        self.assertEqual(data["data"]["klipper_complie_url"], "http://sonicpad.test")
        self.assertEqual(data["data"]["klipper_complie_port"], 80)


class SlowUpstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        time.sleep(0.35)
        body = b'{"ok":true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


class BoundedQueueTests(unittest.TestCase):
    def setUp(self):
        self.up = ThreadingHTTPServer(("127.0.0.1", 0), SlowUpstream)
        self.up.daemon_threads = True
        threading.Thread(target=self.up.serve_forever, daemon=True).start()
        self.proxy = serve("127.0.0.1", 0,
                           "http://127.0.0.1:%d" % self.up.server_address[1],
                           "http://127.0.0.1", 80,
                           max_workers=2, max_queue=1)
        self.port = self.proxy.server_address[1]
        threading.Thread(target=self.proxy.serve_forever, daemon=True).start()

    def tearDown(self):
        self.proxy.shutdown()
        self.proxy.server_close()
        self.up.shutdown()
        self.up.server_close()

    def test_overload_returns_503_instead_of_unbounded_threads(self):
        results = []
        lock = threading.Lock()
        barrier = threading.Barrier(6)

        def one():
            barrier.wait()
            try:
                with urllib.request.urlopen(
                        "http://127.0.0.1:%d/settings/machine_info/" % self.port,
                        timeout=5) as r:
                    code = r.status
            except urllib.error.HTTPError as e:
                code = e.code
                e.close()
            with lock:
                results.append(code)

        workers = [threading.Thread(target=one) for _ in range(6)]
        for w in workers:
            w.start()
        for w in workers:
            w.join(timeout=10)
        self.assertFalse(any(w.is_alive() for w in workers))
        self.assertEqual(len(results), 6)
        self.assertIn(200, results)
        self.assertIn(503, results)


class GuardUpstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    calls = 0
    lie = False
    export_root = None
    data = b"generated-v014-test-bytes"

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(n) if n else b""
        GuardUpstream.calls += 1
        if b'"copy_file"' in body:
            if not GuardUpstream.lie:
                os.makedirs(GuardUpstream.export_root, exist_ok=True)
                with open(os.path.join(GuardUpstream.export_root, "copied.bin"), "wb") as f:
                    f.write(GuardUpstream.data)
            out = b'{"code":"0000","msg":"success"}'
        else:
            out = b'{"code":"0000","msg":"success","data":{"unchanged":true}}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


class BootGuideGuardTests(unittest.TestCase):
    """Runtime guard: only manifest-listed generated assets may be copied and
    a reported success must be backed by actual expected bytes on the USB."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.export = os.path.join(cls.tmp.name, "exudisk")
        os.makedirs(cls.export)
        GuardUpstream.export_root = cls.export
        data = GuardUpstream.data
        origin = "/usr/share/klipper-brain/printer_config/firmware/test.bin"
        cls.origin = origin
        manifest = {
            "schema": "sonicpad-phase3f-bootguide-manifest/1",
            "assets": {origin: {"kind": "file", "sha256": hashlib.sha256(data).hexdigest(),
                                "bytes": len(data)}},
            "directory_assets": {},
        }
        cls.manifest = os.path.join(cls.tmp.name, "manifest.json")
        with open(cls.manifest, "w") as f:
            json.dump(manifest, f)
        cls.up = ThreadingHTTPServer(("127.0.0.1", 0), GuardUpstream)
        cls.up.daemon_threads = True
        threading.Thread(target=cls.up.serve_forever, daemon=True).start()
        cls.proxy = serve("127.0.0.1", 0,
                          "http://127.0.0.1:%d" % cls.up.server_address[1],
                          "http://127.0.0.1", 8000,
                          bootguide_manifest=cls.manifest,
                          bootguide_export_root=cls.export)
        cls.port = cls.proxy.server_address[1]
        threading.Thread(target=cls.proxy.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.proxy.shutdown()
        cls.proxy.server_close()
        cls.up.shutdown()
        cls.up.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        GuardUpstream.lie = False
        for p in os.listdir(self.export):
            fp = os.path.join(self.export, p)
            if os.path.isfile(fp):
                os.unlink(fp)

    def post(self, path, body):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path),
                                     data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=10))

    def test_unknown_firmware_is_blocked_before_vendor(self):
        calls = GuardUpstream.calls
        r = self.post("/files/", {"method": "copy_file", "params": {
            "origin_file": "/usr/share/klipper-brain/printer_config/firmware/missing.bin",
            "target_path": "/mnt/exUDISK"}})
        self.assertEqual(r["code"], "1005")
        self.assertIn("no generated v0.14", r["msg"])
        self.assertEqual(GuardUpstream.calls, calls)

    def test_quarantine_source_is_blocked(self):
        calls = GuardUpstream.calls
        r = self.post("/files/", {"method": "copy_file", "params": {
            "origin_file": "/usr/share/klipper-brain/legacy-mcu-quarantine/firmware/klipper_103_v02.bin",
            "target_path": "/mnt/exUDISK"}})
        self.assertEqual(r["code"], "1005")
        self.assertIn("quarantined", r["msg"])
        self.assertEqual(GuardUpstream.calls, calls)

    def test_manifest_asset_is_copied_and_actual_bytes_verified(self):
        r = self.post("/files/", {"method": "copy_file", "params": {
            "origin_file": self.origin, "target_path": "/mnt/exUDISK"}})
        self.assertEqual(r["code"], "0000")
        self.assertTrue(os.path.isfile(os.path.join(self.export, "copied.bin")))

    def test_reported_success_without_expected_bytes_becomes_explicit_error(self):
        GuardUpstream.lie = True
        r = self.post("/files/", {"method": "copy_file", "params": {
            "origin_file": self.origin, "target_path": "/mnt/exUDISK"}})
        self.assertEqual(r["code"], "1005")
        self.assertIn("verified v0.14 firmware bytes were not found", r["msg"])

    def test_traversal_target_is_refused(self):
        r = self.post("/files/", {"method": "copy_file", "params": {
            "origin_file": self.origin, "target_path": "/mnt/exUDISK/../etc"}})
        self.assertEqual(r["code"], "1005")
        self.assertIn("under /mnt/exUDISK", r["msg"])

    def test_config_install_passes_through_unverified(self):
        r = self.post("/files/", {"method": "copy_file", "params": {
            "origin_file": "/usr/share/klipper-brain/printer_config/config/printer.cfg",
            "target_path": "/mnt/UDISK/printer_config/printer.cfg"}})
        self.assertEqual(r["code"], "0000")


class OtaUpstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    calls = []

    def log_message(self, *a):
        pass

    def _handle(self):
        n = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(n) if n else b""
        OtaUpstream.calls.append((self.command, self.path, body))
        out = json.dumps({
            "code": "0000", "msg": "success",
            "data": {"upstream": "reached"},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(out)

    do_GET = _handle
    do_POST = _handle
    do_OPTIONS = _handle


class OtaIsolationProxyTests(unittest.TestCase):
    """RC6 guard: block online update actions, preserve manual USB/factory."""

    @classmethod
    def setUpClass(cls):
        OtaUpstream.calls = []
        cls.up = ThreadingHTTPServer(("127.0.0.1", 0), OtaUpstream)
        cls.up.daemon_threads = True
        threading.Thread(target=cls.up.serve_forever, daemon=True).start()
        cls.proxy = serve("127.0.0.1", 0,
                          "http://127.0.0.1:%d" % cls.up.server_address[1],
                          "http://127.0.0.1", 8000, ota_isolation=True)
        cls.port = cls.proxy.server_address[1]
        threading.Thread(target=cls.proxy.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.proxy.shutdown()
        cls.proxy.server_close()
        cls.up.shutdown()
        cls.up.server_close()

    def setUp(self):
        OtaUpstream.calls.clear()

    def get(self, path):
        return json.load(urllib.request.urlopen(
            "http://127.0.0.1:%d%s" % (self.port, path), timeout=10))

    def post(self, path, body, content_type="application/json"):
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode()
        elif isinstance(body, bytes):
            data = body
        else:
            data = body.encode()
        req = urllib.request.Request(
            "http://127.0.0.1:%d%s" % (self.port, path), data=data,
            headers={"Content-Type": content_type})
        return json.load(urllib.request.urlopen(req, timeout=10))

    def test_get_info_returns_synthetic_no_update_without_upstream(self):
        r = self.get("/settings/system_upgrade/?method=get_system_upgrade_info")
        self.assertEqual(r["code"], "0000")
        self.assertEqual(r["data"]["current_version"], r["data"]["version"])
        self.assertEqual(r["data"]["current_version"], 0)
        self.assertEqual(r["data"]["download_url"], "")
        self.assertFalse(r["data"]["debug_version_upgrade_change_to_the_official_version"])
        self.assertEqual(OtaUpstream.calls, [])

    def test_json_body_info_is_synthetic_and_does_not_reach_upstream(self):
        r = self.post("/settings/system_upgrade/",
                      {"params": {"method": "get_system_upgrade_info"}})
        self.assertEqual(r["code"], "0000")
        self.assertEqual(r["data"]["version"], 0)
        self.assertEqual(OtaUpstream.calls, [])

    def test_online_actions_are_denied_before_upstream(self):
        for method in ("start_system_upgrade", "start_system_install",
                       "download_system_upgrade_file", "get_upgrade_list"):
            r = self.post("/settings/system_upgrade/", {"method": method})
            self.assertEqual(r["code"], "1006", method)
            self.assertIn("disabled", r["msg"], method)
        self.assertEqual(OtaUpstream.calls, [])

    def test_missing_malformed_or_conflicting_methods_fail_closed(self):
        cases = [
            ("/settings/system_upgrade/", "", "application/json"),
            ("/settings/system_upgrade/", b"{not-json", "application/json"),
            ("/settings/system_upgrade/?method=udisk_upgrade_file",
             {"method": "start_system_upgrade"}, "application/json"),
            ("/settings/system_upgrade/?method=get_system_upgrade_info",
             {"method": "start_system_install"}, "application/json"),
        ]
        for path, body, ctype in cases:
            r = self.post(path, body, ctype)
            self.assertEqual(r["code"], "1006", (path, body))
        self.assertEqual(OtaUpstream.calls, [])

    def test_manual_usb_factory_and_cancel_methods_pass_through(self):
        cases = [
            ("GET", "/settings/system_upgrade/?method=udisk_upgrade_file", None),
            ("POST", "/settings/system_upgrade/", {"method": "udisk_ignore_upgrade"}),
            ("POST", "/settings/system_upgrade/", {"method": "restore_factory"}),
            ("GET", "/settings/system_upgrade/?method=cancel_upgrade", None),
            ("POST", "/settings/system_upgrade/", {"method": "clear_upgrade"}),
            ("POST", "/settings/system_upgrade/", {"method": "get_system_upgrade_progess"}),
        ]
        for verb, path, body in cases:
            r = self.post(path, body) if verb == "POST" else self.get(path)
            self.assertEqual(r["code"], "0000", path)
            self.assertEqual(r["data"], {"upstream": "reached"}, path)
        self.assertEqual(len(OtaUpstream.calls), len(cases))
        self.assertEqual(OtaUpstream.calls[0][1],
                         "/settings/system_upgrade/?method=udisk_upgrade_file")

    def test_form_encoded_manual_method_passes_through(self):
        r = self.post("/settings/system_upgrade/", "method=udisk_upgrade_file",
                      "application/x-www-form-urlencoded")
        self.assertEqual(r["code"], "0000")
        self.assertEqual(r["data"], {"upstream": "reached"})
        self.assertEqual(len(OtaUpstream.calls), 1)

    def test_firmware_upgrade_endpoint_is_fully_denied(self):
        for path, body in (
                ("/settings/firmware/upgrade/?method=get_firmware_upgrade_info", None),
                ("/settings/firmware/upgrade/", {"method": "get_firmware_upgrade_info"})):
            r = self.post(path, body) if body else self.get(path)
            self.assertEqual(r["code"], "1006", path)
        self.assertEqual(OtaUpstream.calls, [])

    def test_normalized_path_variants_are_still_guarded(self):
        for path in (
                "/settings//system_upgrade/?method=start_system_upgrade",
                "/settings/./system_upgrade/?method=start_system_upgrade",
                "/settings/system_upgrade//?method=start_system_upgrade",
                "/%73ettings/system_upgrade/?method=start_system_upgrade"):
            r = self.get(path)
            self.assertEqual(r["code"], "1006", path)
        self.assertEqual(OtaUpstream.calls, [])

    def test_unrelated_settings_and_options_pass_through(self):
        self.assertEqual(
            self.get("/settings/machine_info/?method=get_machine_info")["data"],
            {"upstream": "reached"})
        req = urllib.request.Request(
            "http://127.0.0.1:%d/settings/system_upgrade/" % self.port,
            method="OPTIONS")
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.status, 200)
        self.assertEqual(len(OtaUpstream.calls), 2)

    def test_health_reports_ota_isolation_enabled(self):
        r = self.get("/__sonicpad_health")
        self.assertTrue(r["ota_isolation"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
