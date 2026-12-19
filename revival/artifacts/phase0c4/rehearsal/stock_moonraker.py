#!/usr/bin/env python3
"""Offline mock of a stock vendor Moonraker instance (read-only health only)."""
import argparse
import http.server
import json

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, required=True)
args = ap.parse_args()
# Mimic the observed pre-test degraded states on the real device.
if args.port == 7125:
    connected, state = True, "error"
else:
    connected, state = False, "disconnected"


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/server/info"):
            obj = {"result": {"klippy_connected": connected, "klippy_state": state,
                              "components": ["websockets", "jsonrpc"], "websocket_count": 0}}
            body = json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path.startswith("/printer/info"):
            body = json.dumps({"result": {"state": state}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, fmt, *args):
        pass


http.server.ThreadingHTTPServer(("0.0.0.0", args.port), Handler).serve_forever()
