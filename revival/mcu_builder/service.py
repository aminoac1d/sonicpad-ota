#!/usr/bin/env python3
"""Local SonicPad MCU-builder service.

It preserves the original frontend's /settings/printer/bin/ request/response
contract and the original non-STM32 /api/feedback/update_klipper_bin/ contract,
but executes a versioned local build instead of the vendor /usr/share/klipper
command. No device or network access is performed by the builder itself.
"""
import argparse
import hashlib
import http.client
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
from urllib.parse import urlparse, parse_qs, urlsplit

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
        "session_ttl_seconds": float(os.environ.get("MCU_BUILDER_SESSION_TTL_SECONDS", "3600")),
        "bootguide_manifest": os.environ.get(
            "MCU_BUILDER_BOOTGUIDE_MANIFEST",
            "/usr/share/klipper-brain/bootguide-manifest.json"),
        "vendor_flash_upstream": os.environ.get("MCU_BUILDER_VENDOR_FLASH_UPSTREAM", "").strip(),
    }


class BuildConflict(Exception):
    pass


class BuildManager(object):
    def __init__(self, config):
        self.config = config
        self.max_concurrent = int(config.get("max_concurrent", 2))
        self.session_ttl_seconds = float(config.get("session_ttl_seconds", 3600))
        self.executor = ThreadPoolExecutor(max_workers=self.max_concurrent,
                                           thread_name_prefix="mcu-build")
        self.lock = threading.RLock()
        self.states = {}
        self.builders = {}
        self.sessions = {}

    def _new_session_locked(self, client_key=None):
        now = time.time()
        sid = uuid.uuid4().hex
        self.sessions[sid] = {
            "session_id": sid, "client_key": client_key,
            "created": now, "last_seen": now,
            "expires_at": now + self.session_ttl_seconds,
            "current_build_id": None, "build_ids": [],
        }
        return self.sessions[sid]

    def _session_locked(self, session_id):
        if not session_id:
            return None
        s = self.sessions.get(session_id)
        if not s:
            return None
        if time.time() > s["expires_at"]:
            self.sessions.pop(session_id, None)
            return None
        return s

    def _client_sessions_locked(self, client_key):
        """Return live sessions for a legacy (cookie-less) client scope."""
        now = time.time()
        out = []
        for sid in list(self.sessions):
            s = self.sessions.get(sid)
            if not s:
                continue
            if now > s["expires_at"]:
                self.sessions.pop(sid, None)
                continue
            if client_key is not None and s.get("client_key") == client_key:
                out.append(s)
        return out

    def _resolve_session_locked(self, session_id, client_key):
        """Resolve an explicit session cookie, or one unambiguous legacy scope.

        The original vendor frontend makes cross-origin XHRs without browser
        credentials and sends no session/build ID on its polling request. Its
        stable association is the client address plus User-Agent. That legacy
        scope is usable only when exactly one live session exists for it; more
        than one is ambiguous and is rejected rather than picking a latest
        build. An explicit cookie/session_id is always authoritative.
        """
        if session_id:
            s = self._session_locked(session_id)
            if not s:
                return None, "session missing or expired"
            return s, None
        if client_key is None:
            return None, "missing session association"
        matches = self._client_sessions_locked(client_key)
        if not matches:
            return None, "missing session association"
        if len(matches) > 1:
            return None, "ambiguous legacy client session association"
        return matches[0], None

    def _touch_locked(self, s):
        now = time.time()
        s["last_seen"] = now
        s["expires_at"] = now + self.session_ttl_seconds

    def start(self, config_text, dn=None, session_id=None, client_key=None):
        build_id = uuid.uuid4().hex
        with self.lock:
            if session_id:
                s = self._session_locked(session_id)
                if not s:
                    s = self._new_session_locked(client_key)
            else:
                matches = self._client_sessions_locked(client_key) if client_key is not None else []
                if len(matches) > 1:
                    raise BuildConflict("ambiguous legacy client session association")
                s = matches[0] if matches else self._new_session_locked(client_key)
            current = s.get("current_build_id")
            if current:
                cur = self.states.get(current)
                if cur and cur.get("status") in ("queued", "building", "cancelling"):
                    raise BuildConflict("a build is already in progress for this session")
            state = {
                "build_id": build_id, "session_id": s["session_id"],
                "status": "queued", "created": time.time(),
                "dn_present": bool(dn), "error": None, "result": None,
            }
            builder = Builder(self.config)
            self.states[build_id] = state
            self.builders[build_id] = builder
            s["current_build_id"] = build_id
            s["build_ids"].append(build_id)
            self._touch_locked(s)
        self.executor.submit(self._run, build_id, builder, config_text)
        return s["session_id"], build_id

    def session_exists(self, session_id):
        with self.lock:
            s = self._session_locked(session_id)
            if s:
                self._touch_locked(s)
                return True
            return False

    def current_build(self, session_id, requested_build_id=None, client_key=None):
        """Resolve a session-scoped build; never fall back globally.

        Returns (build_id, reason). A supplied build_id must be the current
        build of that same session. Old builds from repeated generation are
        intentionally not addressable through this association.
        """
        with self.lock:
            s, reason = self._resolve_session_locked(session_id, client_key)
            if not s:
                return None, reason
            bid = s.get("current_build_id")
            if not bid:
                return None, "session has no build"
            if requested_build_id and requested_build_id != bid:
                return None, "build is not the current build for this session"
            if bid not in self.states:
                return None, "build state missing"
            self._touch_locked(s)
            return bid, None

    def session_build_for_url(self, session_id, real_path, client_key=None):
        """Resolve the current session build and verify a path's build directory."""
        with self.lock:
            s, reason = self._resolve_session_locked(session_id, client_key)
            if not s:
                return None, reason
            bid = s.get("current_build_id")
            if not bid:
                return None, "session has no build"
            if os.path.basename(os.path.dirname(os.path.realpath(real_path))) != bid:
                return None, "output is not the current build for this session"
            self._touch_locked(s)
            return bid, None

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

    def _cookie_session_id(self):
        c = SimpleCookie()
        c.load(self.headers.get("Cookie", ""))
        if "mcu_builder_session" in c:
            return c["mcu_builder_session"].value
        return None

    def _request_session_id(self, query=None, body=None):
        """Read session association from cookie or explicit session_id.

        The original vendor frontend sends no build/session ID; its browser
        cookie or unique legacy client scope is its association. Non-browser
        clients may pass the same token as session_id in the query/body.
        Conflicting cookie/body values are rejected, never resolved by
        preference.
        """
        values = []
        cookie = self._cookie_session_id()
        if cookie:
            values.append(cookie)
        params = body.get("params") if isinstance(body, dict) and isinstance(body.get("params"), dict) else {}
        if isinstance(body, dict):
            for src in (body, params):
                if isinstance(src.get("session_id"), str) and src.get("session_id"):
                    values.append(src["session_id"])
        if query:
            for v in query.get("session_id", []):
                if v:
                    values.append(v)
        uniq = set(values)
        if not uniq:
            return None, None
        if len(uniq) > 1:
            return None, "ambiguous session association"
        return next(iter(uniq)), None

    def _client_key(self):
        """Stable legacy association for the original cookie-less UI."""
        ua = self.headers.get("User-Agent", "")
        return (self.client_address[0], ua)

    def _requested_build_id(self, query=None, body=None):
        params = body.get("params") if isinstance(body, dict) and isinstance(body.get("params"), dict) else {}
        values = []
        if isinstance(body, dict) and body.get("build_id"):
            values.append(body["build_id"])
        if isinstance(params, dict) and params.get("build_id"):
            values.append(params["build_id"])
        if query:
            for v in query.get("build_id", []):
                if v:
                    values.append(v)
        uniq = set(values)
        if not uniq:
            return None, None
        if len(uniq) > 1:
            return None, "ambiguous build association"
        return next(iter(uniq)), None

    def _session_cookie(self, session_id):
        return "mcu_builder_session=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d" % (
            session_id, max(1, int(self.manager.session_ttl_seconds)))

    def _reject_session(self, reason):
        self._send({"code": "1004", "msg": "MCU build session rejected: %s" % reason,
                    "data": {"status": "rejected"}})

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
                sid, err = self._request_session_id(q)
                if err:
                    self._reject_session(err)
                    return
                req_bid, berr = self._requested_build_id(q)
                if berr:
                    self._reject_session(berr)
                    return
                bid, reason = self.manager.current_build(sid, req_bid, client_key=self._client_key())
                if not bid:
                    self._reject_session(reason)
                    return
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
                sid, serr = self._request_session_id(q, body)
                if serr and serr.startswith("ambiguous"):
                    self._send({"code": "1005", "msg": serr}, status=400)
                    return
                if sid and not self.manager.session_exists(sid):
                    sid = None  # expired cookie: start a fresh session association
                try:
                    sid, bid = self.manager.start(config_text, params.get("dn"), sid,
                                                  client_key=self._client_key())
                except BuildConflict as ex:
                    self._send({"code": "1005", "msg": str(ex)}, status=409)
                    return
                self._send({"code": "0000",
                            "data": {"build_id": bid, "session_id": sid, "status": "building"}},
                           cookie=self._session_cookie(sid))
                return
            if method == "get_complie_klipper_result":
                sid, err = self._request_session_id(q, body)
                if err:
                    self._reject_session(err)
                    return
                req_bid, berr = self._requested_build_id(q, body)
                if berr:
                    self._reject_session(berr)
                    return
                bid, reason = self.manager.current_build(sid, req_bid, client_key=self._client_key())
                if not bid:
                    self._reject_session(reason)
                    return
                self._send(self.manager.public_result(bid))
                return
            if method == "copy_printer_binary_to_disk":
                self._handle_export(params, q, body)
                return
            if method == "line_write_printer":
                self._handle_line_write(method, params, body, q)
                return
            if method in ("line_write_printer_shell", "write_line_printer_shell",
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
            sid, serr = self._request_session_id(q, body)
            if serr and serr.startswith("ambiguous"):
                self._send({"code": "1005", "msg": serr}, status=400)
                return
            if sid and not self.manager.session_exists(sid):
                sid = None
            try:
                sid, bid = self.manager.start(config_text, body.get("dn"), sid,
                                              client_key=self._client_key())
            except BuildConflict as ex:
                self._send({"code": "1005", "msg": str(ex)}, status=409)
                return
            cookie = self._session_cookie(sid)
            # This legacy endpoint is synchronous: wait for completion, but
            # never expose an unvalidated output.
            deadline = time.time() + self.manager.config.get("timeout_seconds", 600)
            while time.time() < deadline:
                st = self.manager.get(bid)
                if st and st["status"] == "success":
                    self._send({"code": "0000",
                                "config_url": st["result"].get("config_url", ""),
                                "build_id": bid, "session_id": sid},
                               cookie=cookie)
                    return
                if st and st["status"] == "failed":
                    self._send({"code": "1001", "msg": st.get("error", "build failed")}, status=500)
                    return
                time.sleep(0.2)
            self.manager.cancel(bid)
            self._send({"code": "1001", "msg": "build timed out"}, status=504)
            return
        self._send({"code": "1004", "msg": "not found"}, status=404)

    def _handle_export(self, params, query=None, body=None):
        sid, serr = self._request_session_id(query, body)
        if serr:
            self._send({"code": "1005", "msg": "export refused: %s" % serr}, status=400)
            return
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
        req_bid, berr = self._requested_build_id(query, body)
        if berr:
            self._send({"code": "1005", "msg": "export refused: %s" % berr}, status=400)
            return
        try:
            src = self._validated_source(url)
            bid, reason = self.manager.session_build_for_url(sid, src, client_key=self._client_key())
            if not bid:
                raise ValueError(reason)
            if req_bid and req_bid != bid:
                raise ValueError("build is not the current build for this session")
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

    def _handle_line_write(self, method, params, body, query=None):
        """Forward a proven BootGuide direct-flash request to original vendor code.

        Physical flashing is never performed by this builder or in offline
        tests. The original vendor Django backend remains responsible for the
        hardware operation. This path is enabled only when
        MCU_BUILDER_VENDOR_FLASH_UPSTREAM is configured and the requested
        firmware is an exact manifest-listed generated v0.14 asset.
        """
        upstream = self.manager.config.get("vendor_flash_upstream") or ""
        if not upstream:
            self._send({"code": "1005", "msg": "physical flashing is disabled in the offline builder prototype"},
                       status=403)
            return
        config_url = params.get("config_url")
        if not isinstance(config_url, str) or not config_url:
            self._send({"code": "1005", "msg": "line_write_printer requires config_url"}, status=400)
            return
        manifest_path = self.manager.config.get("bootguide_manifest")
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
        except Exception as ex:
            self._send({"code": "1005", "msg": "BootGuide manifest unavailable for direct flash: %s" % type(ex).__name__})
            return
        assets = manifest.get("assets") or {}
        rec = assets.get(config_url)
        if not isinstance(rec, dict) or rec.get("kind") != "file":
            self._send({"code": "1005",
                        "msg": "direct flash blocked: no generated v0.14 BootGuide asset for this model/board",
                        "data": {"status": "blocked"}})
            return
        if (not os.path.isabs(config_url) or ".." in config_url.split("/") or
                config_url != os.path.normpath(config_url)):
            self._send({"code": "1005",
                        "msg": "direct flash blocked: firmware path is outside the generated BootGuide tree",
                        "data": {"status": "blocked"}})
            return
        try:
            if os.path.islink(config_url) or not os.path.isfile(config_url):
                raise ValueError("asset missing or not a regular file")
            if os.path.getsize(config_url) != rec.get("bytes"):
                raise ValueError("asset size mismatch")
            if sha256_file(config_url) != rec.get("sha256"):
                raise ValueError("asset hash mismatch")
        except Exception as ex:
            self._send({"code": "1005",
                        "msg": "direct flash blocked: generated BootGuide asset failed verification: %s" % ex,
                        "data": {"status": "blocked"}})
            return
        parsed = urlsplit(upstream)
        if parsed.scheme != "http" or not parsed.hostname:
            self._send({"code": "1005", "msg": "vendor flash upstream is not configured as http://"}, status=502)
            return
        target = "/settings/printer/bin/"
        qs = getattr(self, "path", "").split("?", 1)
        if len(qs) == 2 and qs[1]:
            target += "?" + qs[1]
        raw = json.dumps(body).encode("utf-8")
        conn = http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=60)
        try:
            conn.request("POST", target, body=raw,
                         headers={"Content-Type": "application/json",
                                  "Content-Length": str(len(raw)),
                                  "Connection": "close"})
            resp = conn.getresponse()
            status = resp.status
            payload = resp.read()
        except Exception as ex:
            self._send({"code": "1005", "msg": "vendor direct-flash backend unavailable: %s" % type(ex).__name__}, status=502)
            return
        finally:
            conn.close()
        try:
            doc = json.loads(payload.decode("utf-8"))
        except Exception:
            self._send({"code": "1005", "msg": "vendor direct-flash backend returned non-JSON"}, status=502)
            return
        self._send(doc, status=status if 200 <= status < 300 else 502)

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
        if manifest.get("build_id") != os.path.basename(build_dir):
            raise ValueError("manifest build_id does not match its output directory")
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
