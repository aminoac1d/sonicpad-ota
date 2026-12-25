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
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import json
import os
import posixpath
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, unquote, urlsplit


DEFAULT_WORKERS = 8
DEFAULT_QUEUE = 32
MAX_REQUEST_BYTES = 16 * 1024 * 1024
BOOTGUIDE_EXPORT_ROOT = "/mnt/exUDISK"
BOOTGUIDE_ERROR_CODE = "1005"
OTA_SYSTEM_UPGRADE_PATH = "/settings/system_upgrade"
OTA_FIRMWARE_UPGRADE_PATH = "/settings/firmware/upgrade"
OTA_NO_UPDATE_METHOD = "get_system_upgrade_info"
OTA_ALLOWED_METHODS = frozenset((
    "udisk_upgrade_file", "udisk_ignore_upgrade", "udisk_update_faq",
    "udisk_update_faq_cancel", "udisk_update_faq_complete",
    "udisk_display_upgrade", "restore_factory", "cancel_upgrade",
    "clear_upgrade", "get_system_upgrade_progess",
))
OTA_BLOCKED_CODE = "1006"
HOP_HEADERS = frozenset((
    "host", "connection", "proxy-connection", "keep-alive", "transfer-encoding",
    "content-length", "date", "server", "upgrade", "te", "trailer",
))


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _snapshot_tree(root):
    """Map relative file path -> (size, mtime_ns); bounded to regular files."""
    out = {}
    if not root or not os.path.isdir(root):
        return out
    for dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            try:
                st = os.lstat(p)
                if not os.path.isfile(p) or os.path.islink(p):
                    continue
                out[os.path.relpath(p, root)] = (st.st_size, st.st_mtime_ns)
            except OSError:
                continue
    return out


def bootguide_guard_decision(path, query, raw_body, content_type, manifest_path):
    """Return a guard decision for a /files/ copy request.

    None means "not a firmware copy; pass through unchanged". A dict with
    ``error`` means reject before contacting the vendor backend. Otherwise the
    dict carries manifest identity and a pre-copy target snapshot to verify the
    actual bytes after the vendor backend returns.
    """
    if (path or "").rstrip("/") != "/files":
        return None
    if _request_method(query, raw_body, content_type) != "copy_file":
        return None
    if not raw_body or "json" not in (content_type or "").lower():
        return None
    try:
        doc = json.loads(raw_body.decode("utf-8"))
    except Exception:
        return None
    params = doc.get("params") if isinstance(doc, dict) else None
    if not isinstance(params, dict):
        return None
    origin = params.get("origin_file") or ""
    target = params.get("target_path") or ""
    if not isinstance(origin, str) or not isinstance(target, str):
        return {"error": "invalid firmware copy request"}
    firmware_marker = "/printer_config/firmware/"
    quarantine_marker = "legacy-mcu-quarantine"
    if firmware_marker not in origin and quarantine_marker not in origin:
        return None
    if quarantine_marker in origin:
        return {"error": "legacy MCU firmware is quarantined and cannot be copied; "
                         "use a generated v0.14 BootGuide asset or Firmware Tools"}
    if not manifest_path:
        return {"error": "BootGuide manifest is not configured; refusing firmware copy"}
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
    except Exception as e:
        return {"error": "BootGuide manifest unavailable: %s" % type(e).__name__}
    assets = manifest.get("assets") or {}
    dirs = manifest.get("directory_assets") or {}
    expected = []
    if origin in assets and assets[origin].get("kind") == "file":
        expected = [(assets[origin].get("sha256"), assets[origin].get("bytes"))]
    elif origin in dirs and dirs[origin].get("kind") == "directory":
        expected = [(v.get("sha256"), v.get("bytes"))
                    for v in (dirs[origin].get("files") or {}).values()]
    else:
        return {"error": "no generated v0.14 BootGuide firmware is available for "
                         "this model/board variant; copy was blocked instead of reporting success"}
    raw_target = target.replace("\\", "/")
    norm_target = posixpath.normpath(raw_target)
    if ".." in raw_target.split("/") or not (
            norm_target == BOOTGUIDE_EXPORT_ROOT or
            norm_target.startswith(BOOTGUIDE_EXPORT_ROOT + "/")):
        return {"error": "BootGuide firmware copy target must be under /mnt/exUDISK"}
    return {"origin": origin, "target": norm_target, "expected": expected,
            "manifest": manifest}


def verify_bootguide_copy(decision, export_local):
    """Return an error string when a reported-success copy lacks expected bytes."""
    before = decision.get("_before")
    after = _snapshot_tree(export_local)
    expected = {(sha, size) for sha, size in decision.get("expected", [])
                if sha and isinstance(size, int)}
    found = set()
    for rel, (size, mtime_ns) in after.items():
        if before is not None and before.get(rel) == (size, mtime_ns):
            continue
        if not any(size == exp_size for _sha, exp_size in expected):
            continue
        try:
            digest = _sha256_file(os.path.join(export_local, rel))
        except OSError:
            continue
        for sha, exp_size in expected:
            if size == exp_size and digest == sha:
                found.add((sha, exp_size))
    missing = expected - found
    if not expected or missing:
        return ("copy reported success but verified v0.14 firmware bytes were not found "
                "on the target; refusing false success")
    return None


def _request_method(query, raw_body, content_type):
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
            d = parse_qs(raw_body.decode("utf-8"))
            if d.get("method"):
                return d["method"][0]
        except Exception:
            pass
    return None


def _ota_request_methods(query, raw_body, content_type):
    """Collect every method token the vendor backend could interpret.

    The vendor API accepts the method in the query string or in a JSON/form
    body (sometimes nested under ``params``).  Collecting all of them prevents
    a conflicting query/body pair from smuggling an online-update action past
    the policy check.
    """
    methods = set()
    q = (query or "").lstrip("?")
    if q:
        try:
            for value in parse_qs(q, keep_blank_values=True).get("method", []):
                if isinstance(value, str) and value:
                    methods.add(value)
        except Exception:
            pass
    if raw_body:
        ctype = (content_type or "").lower()
        if "json" in ctype:
            try:
                body = json.loads(raw_body.decode("utf-8"))
            except Exception:
                body = None
            if isinstance(body, dict):
                for container in (body, body.get("params")):
                    if isinstance(container, dict):
                        value = container.get("method")
                        if isinstance(value, str) and value:
                            methods.add(value)
        if "x-www-form-urlencoded" in ctype:
            try:
                for value in parse_qs(raw_body.decode("utf-8"),
                                      keep_blank_values=True).get("method", []):
                    if isinstance(value, str) and value:
                        methods.add(value)
            except Exception:
                pass
    return methods


def _normalize_ota_path(path):
    """Normalize path spellings before deciding whether the policy applies."""
    value = path or ""
    for _ in range(3):
        decoded = unquote(value)
        if decoded == value:
            break
        value = decoded
    value = value.replace("\\", "/")
    value = "/" + value.lstrip("/")
    value = posixpath.normpath(value)
    if value != "/":
        value = value.rstrip("/")
    return value


def ota_no_update_response():
    """Benign success-shaped response carrying no update offer."""
    return {
        "code": "0000",
        "msg": "success",
        "data": {
            "current_version": 0,
            "version": 0,
            "current_version_no": "",
            "version_no": "",
            "current_no": "",
            "download_url": "",
            "download": "",
            "debug_version_upgrade_change_to_the_official_version": False,
            "upgrade_command": False,
            "is_must_upgrade": 0,
            "version_explain": [],
            "version_explain_zh": [],
            "version_explain_japanese": [],
        },
    }


def ota_deny_response(reason=None):
    reason = reason or ("online Creality firmware checks/downloads/installs are "
                        "disabled by RC6 OTA isolation")
    return {
        "code": OTA_BLOCKED_CODE,
        "msg": reason,
        "data": {"reason": reason, "policy": "rc6-ota-isolation"},
    }


def ota_guard_decision(path, query, raw_body, content_type):
    """Return the RC6 OTA policy action, or None for an unrelated request.

    ``synthetic_no_update`` makes the vendor automatic-check UI see a valid
    "no update" response without contacting the vendor backend.  ``deny``
    rejects online update actions before they can reach the backend.  Manual
    USB update, factory reset and their UI helper methods pass through
    unchanged.
    """
    normalized = _normalize_ota_path(path)
    if normalized == OTA_FIRMWARE_UPGRADE_PATH:
        return {"action": "deny",
                "reason": "the online firmware-upgrade API is disabled by RC6 OTA isolation",
                "methods": sorted(_ota_request_methods(query, raw_body, content_type))}
    if normalized != OTA_SYSTEM_UPGRADE_PATH:
        return None
    methods = _ota_request_methods(query, raw_body, content_type)
    if methods == {OTA_NO_UPDATE_METHOD}:
        return {"action": "synthetic_no_update", "methods": sorted(methods)}
    if methods and methods <= OTA_ALLOWED_METHODS:
        return None
    return {"action": "deny",
            "reason": ("online Creality system-upgrade actions are disabled by RC6 OTA isolation; "
                       "manual USB update and factory reset remain available"),
            "methods": sorted(methods)}


class RoutingProxyServer(HTTPServer):
    """HTTP server with a fixed worker pool and a bounded wait queue.

    Phase 3D's 2-hour lab showed the old ``ThreadingHTTPServer`` (one new
    thread per request) growing from 44 MB to 160 MB RSS under QEMU while
    remaining functionally healthy.  The worker-pool change removes repeated
    thread creation from the request path; a bounded queue also gives
    backpressure instead of spawning without limit.
    """

    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, server_address, handler, max_workers=None, max_queue=None):
        super().__init__(server_address, handler)
        workers = int(max_workers if max_workers is not None
                      else os.environ.get("MCU_BUILDER_ROUTING_WORKERS", DEFAULT_WORKERS))
        workers = max(1, min(workers, 32))
        queue = int(max_queue if max_queue is not None
                    else os.environ.get("MCU_BUILDER_ROUTING_QUEUE", DEFAULT_QUEUE))
        queue = max(0, min(queue, 256))
        self.max_workers = workers
        self.max_queue = queue
        self._executor = ThreadPoolExecutor(max_workers=workers,
                                            thread_name_prefix="sp-routing")
        self._slots = threading.BoundedSemaphore(workers + queue)
        self._closing = threading.Event()

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            try:
                body = b'{"code":"proxy_busy","msg":"routing proxy is busy"}'
                request.sendall(
                    b"HTTP/1.1 503 Service Unavailable\r\n"
                    b"Content-Type: application/json\r\n"
                    b"Content-Length: " + str(len(body)).encode("ascii") +
                    b"\r\nConnection: close\r\n\r\n" + body)
            except Exception:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            self._executor.submit(self._serve_request, request, client_address)
        except RuntimeError:
            # Server is shutting down.
            self._slots.release()
            self.shutdown_request(request)

    def _serve_request(self, request, client_address):
        try:
            self.finish_request(request, client_address)
        except Exception:
            self.handle_error(request, client_address)
        finally:
            try:
                self.shutdown_request(request)
            finally:
                self._slots.release()

    def handle_error(self, request, client_address):
        # A disconnected browser or nginx retry is not an application error;
        # keep stderr bounded instead of printing a traceback per request.
        if getattr(self, "verbose", False):
            super().handle_error(request, client_address)

    def server_close(self):
        self._closing.set()
        try:
            super().server_close()
        finally:
            self._executor.shutdown(wait=True, cancel_futures=True)


class RoutingProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if getattr(self.server, "verbose", False):
            BaseHTTPRequestHandler.log_message(self, fmt, *args)

    def _forward(self):
        raw = b""
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            self._send(400, "application/json",
                       b'{"code":"bad_request","msg":"invalid Content-Length"}')
            return
        if length < 0 or length > MAX_REQUEST_BYTES:
            self._send(413, "application/json",
                       b'{"code":"request_too_large","msg":"request body too large"}')
            return
        if length:
            raw = self.rfile.read(length)
        parsed_path = urlsplit(self.path)
        content_type = self.headers.get("Content-Type", "")
        if (getattr(self.server, "ota_isolation", False) and
                self.command != "OPTIONS"):
            ota_decision = ota_guard_decision(parsed_path.path, parsed_path.query,
                                              raw, content_type)
            if ota_decision and ota_decision["action"] == "synthetic_no_update":
                self._send(200, "application/json",
                           json.dumps(ota_no_update_response()).encode("utf-8"))
                return
            if ota_decision and ota_decision["action"] == "deny":
                self._send(200, "application/json",
                           json.dumps(ota_deny_response(ota_decision.get("reason"))).encode("utf-8"))
                return
        guard_decision = bootguide_guard_decision(
            parsed_path.path, parsed_path.query, raw, content_type,
            getattr(self.server, "bootguide_manifest", None))
        if guard_decision and guard_decision.get("error"):
            msg = guard_decision["error"]
            self._send(200, "application/json",
                       json.dumps({"code": BOOTGUIDE_ERROR_CODE, "msg": msg,
                                  "data": {"reason": msg}}).encode("utf-8"))
            return
        guard_export_local = None
        if guard_decision:
            export_root = getattr(self.server, "bootguide_export_root", None)
            target = guard_decision["target"]
            if export_root:
                suffix = target[len(BOOTGUIDE_EXPORT_ROOT):].lstrip("/")
                guard_export_local = os.path.join(export_root, suffix) if suffix else export_root
            else:
                guard_export_local = target
            guard_decision["_before"] = _snapshot_tree(guard_export_local)
        headers = {}
        for k, v in self.headers.items():
            if k.lower() in HOP_HEADERS:
                continue
            headers[k] = v
        if raw or self.command in ("POST", "PUT", "PATCH"):
            headers["Content-Length"] = str(len(raw))
        # One short-lived upstream connection per request.  Closing it avoids
        # retaining idle sockets/response objects in a long-running worker.
        headers["Connection"] = "close"
        conn = http.client.HTTPConnection(
            self.server.upstream_host, self.server.upstream_port,
            timeout=self.server.upstream_timeout)
        try:
            conn.request(self.command, self.path,
                         body=raw if raw or self.command in ("POST", "PUT", "PATCH") else None,
                         headers=headers)
            resp = conn.getresponse()
            status = resp.status
            body = resp.read()
            ctype = resp.getheader("Content-Type", "application/octet-stream")
            resp_headers = [(k, v) for k, v in resp.getheaders()
                            if k.lower() not in HOP_HEADERS]
        except Exception as e:
            self._send(502, "application/json", json.dumps({"code": "proxy_error", "msg": str(e)}).encode())
            return
        finally:
            conn.close()
        if guard_decision and status == 200:
            try:
                doc = json.loads(body.decode("utf-8"))
            except Exception:
                doc = None
            if isinstance(doc, dict) and doc.get("code") == "0000":
                err = verify_bootguide_copy(guard_decision, guard_export_local)
                if err:
                    body = json.dumps({"code": BOOTGUIDE_ERROR_CODE, "msg": err,
                                       "data": {"reason": err}}).encode("utf-8")
                    ctype = "application/json"
                    resp_headers = []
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
        # BaseHTTPRequestHandler only closes when close_connection is set; the
        # response header alone is not enough and a keep-alive client could
        # otherwise pin one of the fixed worker threads indefinitely.
        self.close_connection = True
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_GET(self):
        if urlsplit(self.path).path == "/__sonicpad_health":
            body = json.dumps({
                "status": "ok",
                "service": "sonicpad-routing-proxy",
                "upstream": self.server.upstream,
                "dynamic_origin": bool(self.server.dynamic_origin),
                "workers": self.server.max_workers,
                "queue": self.server.max_queue,
                "bootguide_guard": bool(getattr(self.server, "bootguide_manifest", None)),
                "ota_isolation": bool(getattr(self.server, "ota_isolation", False)),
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
          dynamic_origin=False, max_workers=None, max_queue=None,
          upstream_timeout=30.0, bootguide_manifest=None,
          bootguide_export_root=None, ota_isolation=False):
    server = RoutingProxyServer((host, port), RoutingProxyHandler,
                                max_workers=max_workers, max_queue=max_queue)
    server.upstream = upstream.rstrip("/")
    parsed = urlsplit(server.upstream)
    if parsed.scheme != "http" or not parsed.hostname:
        raise ValueError("routing proxy upstream must be an http:// URL")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("routing proxy upstream must not contain a path")
    server.upstream_host = parsed.hostname
    server.upstream_port = parsed.port or 80
    server.upstream_timeout = float(upstream_timeout)
    server.local_origin = local_origin.rstrip("/")
    server.local_port = int(local_port)
    server.dynamic_origin = bool(dynamic_origin)
    server.bootguide_manifest = bootguide_manifest
    server.bootguide_export_root = bootguide_export_root
    server.ota_isolation = bool(ota_isolation)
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
    ap.add_argument("--workers", type=int,
                    default=int(os.environ.get("MCU_BUILDER_ROUTING_WORKERS", str(DEFAULT_WORKERS))),
                    help="fixed worker pool size (default %d)" % DEFAULT_WORKERS)
    ap.add_argument("--bootguide-manifest",
                    default=os.environ.get("MCU_BUILDER_BOOTGUIDE_MANIFEST",
                                           "/usr/share/klipper-brain/bootguide-manifest.json"),
                    help="generated BootGuide manifest used to guard /files/ firmware copies")
    ap.add_argument("--bootguide-export-root",
                    default=os.environ.get("MCU_BUILDER_BOOTGUIDE_EXPORT_ROOT") or None,
                    help="local map for /mnt/exUDISK during isolated labs")
    ap.add_argument("--ota-isolation", action="store_true",
                    default=os.environ.get("MCU_BUILDER_OTA_ISOLATION", "") == "1",
                    help="disable Creality online OTA while preserving manual USB update and factory reset")
    args = ap.parse_args(argv)
    server = serve(args.host, args.port, args.upstream, args.local_origin, args.local_port,
                   dynamic_origin=args.dynamic_origin, max_workers=args.workers,
                   bootguide_manifest=args.bootguide_manifest,
                   bootguide_export_root=args.bootguide_export_root,
                   ota_isolation=args.ota_isolation)
    print("routing proxy on %s:%d -> %s; get_server_url -> %s:%d (dynamic=%s, ota_isolation=%s)" %
          (args.host, args.port, args.upstream, args.local_origin, args.local_port,
           args.dynamic_origin, args.ota_isolation), flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
