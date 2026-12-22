#!/usr/bin/env python3
"""Offline test for the targeted get_server_url routing proxy."""
import json
import threading
import unittest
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
