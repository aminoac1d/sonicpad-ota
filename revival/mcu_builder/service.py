#!/usr/bin/env python3
"""Local SonicPad MCU-builder service.

It preserves the original frontend's /settings/printer/bin/ request/response
contract and the original non-STM32 /api/feedback/update_klipper_bin/ contract,
but executes a versioned local build instead of the vendor /usr/share/klipper
command. No device or network access is performed by the builder itself.
"""
import argparse
import hashlib
import json
import os
import signal
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import urlparse, parse_qs

from .core import (Builder, BuildError, PINNED_SOURCE_SHA256, sha256_file)
from .profiles import PROFILES


def env_config():
    return {
        "source_archive": os.environ.get(
            "MCU_BUILDER_SOURCE_ARCHIVE",
            "/opt/sonicpad-mcu-builder/sources/klipper-v0.14.0.tar.gz"),
        "source_sha256": os.environ.get("MCU_BUILDER_SOURCE_SHA256", PINNED_SOURCE_SHA256),
        "workspace_root": os.environ.get(
            "MCU_BUILDER_WORKSPACE_ROOT", "/mnt/UDISK/sonicpad-runtime/mcu-build/workspaces"),
        "output_root": os.environ.get(
            "MCU_BUILDER_OUTPUT_ROOT", "/mnt/UDISK/.crealityprint/klipper_out"),
        "export_root": os.environ.get("MCU_BUILDER_EXPORT_ROOT", "/mnt/exUDISK"),
        "logs_root": os.environ.get(
            "MCU_BUILDER_LOGS_ROOT", "/mnt/UDISK/sonicpad-runtime/mcu-build/logs"),
        "toolchain_paths": [p for p in os.environ.get("MCU_BUILDER_TOOLCHAIN_PATH", "").split(os.pathsep) if p],
        "jobs": int(os.environ.get("MCU_BUILDER_JOBS", "6")),
        "timeout_seconds": float(os.environ.get("MCU_BUILDER_TIMEOUT_SECONDS", "600")),
        "min_free_bytes": int(os.environ.get("MCU_BUILDER_MIN_FREE_BYTES", str(512 * 1024 * 1024))),
        "version": os.environ.get("MCU_BUILDER_VERSION", "v0.14.0+c9559fa"),
        "max_concurrent": int(os.environ.get("MCU_BUILDER_MAX_CONCURRENT", "2")),
    }


class BuildManager(object):
    def __init__(self, config):
        self.config = config
        self.max_concurrent = int(config.get("max_concurrent", 2))
        self.executor = ThreadPoolExecutor(max_workers=self.max_concurrent,
                                           thread_name_prefix="mcu-build")
        self.lock = threading.RLock()
        self.states = {}
        self.builders = {}
        self.latest_id = None

    def start(self, config_text, dn=None):
        build_id = uuid.uuid4().hex
        state = {
            "build_id": build_id, "status": "queued", "created": time.time(),
            "dn_present": bool(dn), "error": None, "result": None,
        }
        builder = Builder(self.config)
        with self.lock:
            self.states[build_id] = state
            self.builders[build_id] = builder
            self.latest_id = build_id
        self.executor.submit(self._run, build_id, builder, config_text)
        return build_id

    def _run(self, build_id, builder, config_text):
        with self.lock:
            st = self.states[build_id]
            if st["status"] == "cancelled":
                return
            st["status"] = "building"
            st["started"] = time.time()
        try:
            result = builder.build(config_text, build_id=build_id)
            with self.lock:
                self.states[build_id]["status"] = "success"
                self.states[build_id]["result"] = result
                self.states[build_id]["finished"] = time.time()
        except BuildError as ex:
            with self.lock:
                self.states[build_id]["status"] = "failed"
                self.states[build_id]["error"] = str(ex)
                self.states[build_id]["error_type"] = type(ex).__name__
                self.states[build_id]["log_tail"] = (ex.log_tail or "")[-4000:]
                self.states[build_id]["finished"] = time.time()
        except Exception as ex:
            with self.lock:
                self.states[build_id]["status"] = "failed"
                self.states[build_id]["error"] = "internal error: %s" % ex
                self.states[build_id]["finished"] = time.time()

    def get(self, build_id):
        with self.lock:
            st = self.states.get(build_id)
            return dict(st) if st else None

    def cancel(self, build_id):
        with self.lock:
            b = self.builders.get(build_id)
        if b is not None:
            b.cancel()
            with self.lock:
                st = self.states.get(build_id)
                if st and st["status"] in ("queued", "building"):
                    st["status"] = "cancelling"

    def cancel_all(self):
        with self.lock:
            ids = list(self.builders.keys())
        for i in ids:
            self.cancel(i)

    def public_result(self, build_id):
        st = self.get(build_id)
        if not st:
            return {"code": "1004", "data": {"status": "unknown"}}
        data = {"build_id": build_id, "status": st["status"]}
        if st["status"] == "success" and st.get("result"):
            data["config_url"] = st["result"].get("config_url", "")
            data["manifest"] = st["result"].get("manifest", {})
            data["config_url"] = st["result"].get("config_url", "")
        elif st["status"] == "failed":
            data["error"] = st.get("error", "build failed")
        return {"code": "0000", "data": data}


class Handler(BaseHTTPRequestHandler):
    server_version = "SonicPad-MCU-Builder/1"
    protocol_version = "HTTP/1.1"

    @property
    def manager(self):
        return self.server.manager

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _cors(self):
        return {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "*",
            "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
        }

    def _send(self, obj, status=200, cookie=None):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in self._cors().items():
            self.send_header(k, v)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(raw)

    def _json_body(self):
        n = int(self.headers.get("Content-Length", "0") or "0")
        if n > 1024 * 1024:
            raise ValueError("request too large")
        raw = self.rfile.read(n) if n else b"{}"
        obj = json.loads(raw.decode("utf-8"))
        if not isinstance(obj, dict):
            raise ValueError("JSON body must be an object")
        return obj

    def _cookie_build_id(self):
        c = SimpleCookie()
        c.load(self.headers.get("Cookie", ""))
        if "mcu_build_id" in c:
            return c["mcu_build_id"].value
        return None

    def _resolve_build(self):
        bid = self._cookie_build_id()
        if bid:
            return bid
        return self.manager.latest_id

    def _method_from(self, query, body=None):
        if body and isinstance(body.get("method"), str):
            return body["method"]
        if query:
            return query.get("method", [""])[0]
        return ""

    def do_OPTIONS(self):
        self.send_response(204)
        for k, v in self._cors().items():
            self.send_header(k, v)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ("/health", "/health/"):
            self._send({"status": "ok", "service": "sonicpad-mcu-builder",
                        "source_version": "v0.14.0",
                        "source_commit": "c9559fa04ec6b11fb1a9a1610903546319fcf310",
                        "profiles": sorted(PROFILES.keys())})
            return
        if u.path.rstrip("/") == "/settings/printer/bin":
            method = self._method_from(q)
            if method == "get_complie_klipper_result":
                bid = self._resolve_build()
                if not bid:
                    self._send({"code": "0000", "data": {"config_url": "", "status": "unknown"}})
                else:
                    self._send(self.manager.public_result(bid))
                return
            if method in ("get_machine_info", "printer_usb_inserted_status"):
                self._send({"code": "0000", "data": {}})
                return
            self._send({"code": "1004", "msg": "unknown GET method"}, status=404)
            return
        self._send({"code": "1004", "msg": "not found"}, status=404)

    def do_POST(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            body = self._json_body()
        except Exception as ex:
            self._send({"code": "1001", "msg": "invalid JSON: %s" % ex}, status=400)
            return
        if u.path.rstrip("/") == "/settings/printer/bin":
            method = self._method_from(q, body)
            params = body.get("params") if isinstance(body.get("params"), dict) else body
            if method == "async_complie_klipper":
                config_text = params.get("config_text")
                if not isinstance(config_text, str):
                    self._send({"code": "1001", "msg": "config_text missing"}, status=400)
                    return
                bid = self.manager.start(config_text, params.get("dn"))
                cookie = "mcu_build_id=%s; Path=/; SameSite=Lax" % bid
                self._send({"code": "0000", "data": {"build_id": bid, "status": "building"}},
                           cookie=cookie)
                return
            if method == "get_complie_klipper_result":
                bid = self._resolve_build()
                self._send(self.manager.public_result(bid) if bid else
                           {"code": "0000", "data": {"config_url": "", "status": "unknown"}})
                return
            if method == "copy_printer_binary_to_disk":
                self._handle_export(params)
                return
            if method in ("line_write_printer", "line_write_printer_shell", "write_line_printer_shell",
                          "start_factory_klipper", "klipper_service_test"):
                self._send({"code": "1005", "msg": "physical flashing is disabled in the offline builder prototype"},
                           status=403)
                return
            self._send({"code": "1004", "msg": "unknown method %r" % method}, status=404)
            return
        if u.path in ("/api/feedback/update_klipper_bin/", "/api/feedback/update_klipper_bin"):
            config_text = body.get("config_text")
            if config_text is None and isinstance(body.get("params"), dict):
                config_text = body["params"].get("config_text")
            if not isinstance(config_text, str):
                self._send({"code": "1001", "msg": "config_text missing"}, status=400)
                return
            bid = self.manager.start(config_text, body.get("dn"))
            # This legacy endpoint is synchronous: wait for completion, but
            # never expose an unvalidated output.
            deadline = time.time() + self.manager.config.get("timeout_seconds", 600)
            while time.time() < deadline:
                st = self.manager.get(bid)
                if st and st["status"] == "success":
                    self._send({"code": "0000",
                                "config_url": st["result"].get("config_url", ""),
                                "build_id": bid})
                    return
                if st and st["status"] == "failed":
                    self._send({"code": "1001", "msg": st.get("error", "build failed")}, status=500)
                    return
                time.sleep(0.2)
            self.manager.cancel(bid)
            self._send({"code": "1001", "msg": "build timed out"}, status=504)
            return
        self._send({"code": "1004", "msg": "not found"}, status=404)

    def _handle_export(self, params):
        url = params.get("url")
        u_path = params.get("u_path")
        if not isinstance(url, str) or not url:
            self._send({"code": "1001", "msg": "url missing"}, status=400)
            return
        if u_path is None:
            u_path = "/mnt/exUDISK"
        if not isinstance(u_path, str):
            self._send({"code": "1001", "msg": "u_path invalid"}, status=400)
            return
        try:
            src = self._validated_source(url)
            dest = self._resolve_export_path(u_path, os.path.basename(src))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            tmp = dest + ".tmp." + uuid.uuid4().hex
            with open(src, "rb") as fi, open(tmp, "wb") as fo:
                while True:
                    b = fi.read(1024 * 1024)
                    if not b:
                        break
                    fo.write(b)
                fo.flush()
                os.fsync(fo.fileno())
            if sha256_file(src) != sha256_file(tmp):
                os.unlink(tmp)
                raise ValueError("exported file hash mismatch")
            os.replace(tmp, dest)
            self._send({"code": "0000", "data": dest})
        except Exception as ex:
            self._send({"code": "1005", "msg": "export refused: %s" % ex}, status=400)

    def _validated_source(self, url):
        root = os.path.realpath(self.manager.config["output_root"])
        if not os.path.isabs(url):
            raise ValueError("build output URL must be an absolute path")
        real = os.path.realpath(url)
        if not (real == root or real.startswith(root + os.sep)):
            raise ValueError("build output is outside the builder output root")
        build_dir = os.path.dirname(real)
        manifest_path = os.path.join(build_dir, "manifest.json")
        if not os.path.isfile(manifest_path):
            raise ValueError("build manifest missing")
        with open(manifest_path) as f:
            manifest = json.load(f)
        if manifest.get("status") != "success":
            raise ValueError("build is not successful")
        key = os.path.basename(real)
        expected = manifest.get("outputs", {}).get(key, {}).get("sha256")
        if not expected:
            raise ValueError("file is not a validated output")
        if sha256_file(real) != expected:
            raise ValueError("validated output hash mismatch (stale or tampered binary)")
        return real

    def _resolve_export_path(self, u_path, basename):
        root = os.path.realpath(self.manager.config["export_root"])
        p = u_path.strip()
        if p == "/mnt/exUDISK" or p.startswith("/mnt/exUDISK/"):
            rel = p[len("/mnt/exUDISK"):].lstrip("/")
        elif os.path.isabs(p):
            raise ValueError("export path outside simulated USB root")
        else:
            rel = p
        # Reject traversal and resolve under the export root.
        parts = []
        for part in rel.replace("\\", "/").split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                raise ValueError("export path traversal refused")
            parts.append(part)
        dest_dir = os.path.join(root, *parts) if parts else root
        dest_dir = os.path.realpath(dest_dir)
        if not (dest_dir == root or dest_dir.startswith(root + os.sep)):
            raise ValueError("export path escapes USB root")
        return os.path.join(dest_dir, basename)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8070)
    args = ap.parse_args(argv)
    cfg = env_config()
    manager = BuildManager(cfg)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.manager = manager
    server.daemon_threads = True

    def stop(signum, frame):
        manager.cancel_all()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    sys.stderr.write("SonicPad MCU builder listening on %s:%d\n" % (args.host, args.port))
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        manager.cancel_all()
        manager.executor.shutdown(wait=False)
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
