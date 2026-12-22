#!/usr/bin/env python3
"""Targeted get_server_url routing proxy for MCU generation.

This reverse proxy sits in front of the original vendor backend. It changes
only the JSON response for ``method=get_server_url``: the MCU compile URL and
port are rewritten to the local, same-origin builder route. Every other method,
path, header and body passes through unchanged. The proxy does not call any
external network service; its upstream is explicitly configured.

The original frontend reads this endpoint for the non-STM32 compile branch.
Routing that branch through the same origin as the UI keeps the original
browser cookie session association intact for polling and export, without
changing the original frontend or vendor services.
"""
import argparse
import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


def _request_method(query, raw_body, content_type):
    from urllib.parse import parse_qs
    q = (query or "").lstrip("?")
    if q:
        d = parse_qs(q)
        if d.get("method"):
            return d["method"][0]
    if raw_body and "json" in (content_type or "").lower():
        try:
            body = json.loads(raw_body.decode("utf-8"))
            if isinstance(body, dict) and isinstance(body.get("method"), str):
                return body["method"]
            params = body.get("params") if isinstance(body, dict) else None
            if isinstance(params, dict) and isinstance(params.get("method"), str):
                return params["method"]
        except Exception:
            pass
    if raw_body and "x-www-form-urlencoded" in (content_type or "").lower():
        try:
            from urllib.parse import parse_qs
            d = parse_qs(raw_body.decode("utf-8"))
            if d.get("method"):
                return d["method"][0]
        except Exception:
            pass
    return None


class RoutingProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if getattr(self.server, "verbose", False):
            BaseHTTPRequestHandler.log_message(self, fmt, *args)

    def _forward(self):
        raw = b""
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length:
            raw = self.rfile.read(length)
        upstream = self.server.upstream + self.path
        headers = {}
        for k, v in self.headers.items():
            if k.lower() in ("host", "connection", "proxy-connection", "keep-alive", "transfer-encoding", "content-length"):
                continue
            headers[k] = v
        if raw:
            headers["Content-Length"] = str(len(raw))
        req = urllib.request.Request(upstream, data=raw if raw or self.command in ("POST", "PUT") else None,
                                     headers=headers, method=self.command)
        hop = ("host", "connection", "proxy-connection", "keep-alive",
               "transfer-encoding", "content-length", "date", "server")
        try:
            resp = urllib.request.urlopen(req, timeout=30)
            status = resp.status
            body = resp.read()
            ctype = resp.headers.get("Content-Type", "application/octet-stream")
            resp_headers = [(k, v) for k, v in resp.headers.items() if k.lower() not in hop]
        except urllib.error.HTTPError as e:
            status = e.code
            body = e.read()
            ctype = e.headers.get("Content-Type", "application/octet-stream") if e.headers else "text/plain"
            resp_headers = [(k, v) for k, v in (e.headers.items() if e.headers else []) if k.lower() not in hop]
        except Exception as e:
            self._send(502, "application/json", json.dumps({"code": "proxy_error", "msg": str(e)}).encode())
            return
        method = _request_method(urlsplit(self.path).query, raw, self.headers.get("Content-Type", ""))
        if method == "get_server_url" and "json" in (ctype or "").lower():
            try:
                doc = json.loads(body.decode("utf-8"))
                data = doc.get("data")
                if isinstance(data, dict):
                    origin = self.server.local_origin
                    port = self.server.local_port
                    if getattr(self.server, "dynamic_origin", False):
                        host_header = (self.headers.get("X-Forwarded-Host") or
                                       self.headers.get("Host") or "")
                        host_header = host_header.split(",")[0].strip()
                        if host_header.startswith("["):
                            hostname = host_header.split("]")[0] + "]"
                        else:
                            hostname = host_header.split(":")[0]
                        if hostname:
                            origin = "http://" + hostname
                    data["klipper_complie_url"] = origin
                    data["klipper_complie_port"] = port
                    data["mcu_builder_routing"] = "same-origin-local-builder"
                    body = json.dumps(doc).encode("utf-8")
            except Exception:
                # Never alter a response we cannot parse as the original JSON.
                pass
        self._send(status, ctype, body, resp_headers)

    def _send(self, status, ctype, body, extra_headers=None):
        self.send_response(status)
        sent = {k.lower() for k, _ in (extra_headers or [])}
        for k, v in (extra_headers or []):
            self.send_header(k, v)
        if "content-type" not in sent:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        if urlsplit(self.path).path == "/__sonicpad_health":
            body = json.dumps({
                "status": "ok",
                "service": "sonicpad-routing-proxy",
                "upstream": self.server.upstream,
                "dynamic_origin": bool(self.server.dynamic_origin),
            }).encode("utf-8")
            self._send(200, "application/json", body)
            return
        self._forward()

    def do_POST(self):
        self._forward()

    def do_OPTIONS(self):
        self._forward()

    def do_PUT(self):
        self._forward()

    def do_DELETE(self):
        self._forward()

    def do_HEAD(self):
        self._forward()

    def do_PATCH(self):
        self._forward()


def serve(host, port, upstream, local_origin, local_port, verbose=False,
          dynamic_origin=False):
    server = ThreadingHTTPServer((host, port), RoutingProxyHandler)
    server.upstream = upstream.rstrip("/")
    server.local_origin = local_origin.rstrip("/")
    server.local_port = int(local_port)
    server.dynamic_origin = bool(dynamic_origin)
    server.verbose = verbose
    server.daemon_threads = True
    return server


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("MCU_BUILDER_ROUTING_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("MCU_BUILDER_ROUTING_PORT", "8005")))
    ap.add_argument("--upstream", default=os.environ.get("MCU_BUILDER_ROUTING_UPSTREAM", "http://127.0.0.1:8004"))
    ap.add_argument("--local-origin", default=os.environ.get("MCU_BUILDER_ROUTING_ORIGIN", "http://127.0.0.1"))
    ap.add_argument("--local-port", type=int, default=int(os.environ.get("MCU_BUILDER_ROUTING_ORIGIN_PORT", "8000")))
    ap.add_argument("--dynamic-origin", action="store_true",
                    default=os.environ.get("MCU_BUILDER_ROUTING_DYNAMIC_ORIGIN", "") == "1",
                    help="rewrite the origin to the request Host header (same-origin deployment)")
    args = ap.parse_args(argv)
    server = serve(args.host, args.port, args.upstream, args.local_origin, args.local_port,
                   dynamic_origin=args.dynamic_origin)
    print("routing proxy on %s:%d -> %s; get_server_url -> %s:%d (dynamic=%s)" %
          (args.host, args.port, args.upstream, args.local_origin, args.local_port,
           args.dynamic_origin), flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
