#!/usr/bin/env python3
"""Phase 0C-3 extended offline stability test runner (stdlib only).

Intended to run inside sp-ui, against sp-runtime:7125 and optionally
sp-backend:8004. It keeps a WebSocket alive, repeatedly calls the HTTP API,
sends simulated G-code workloads, exercises ping/pong heartbeat, client
timeouts, forced WebSocket reconnects, and a Klipper RESTART recovery.
It writes a compact JSON summary and progress log to the output directory.
"""
import base64
import errno
import json
import math
import os
import signal
import socket
import struct
import sys
import threading
import time
import urllib.parse

HOST = os.environ.get("C3_HOST", "sp-runtime")
PORT = int(os.environ.get("C3_PORT", "7125"))
DURATION = float(sys.argv[1]) if len(sys.argv) > 1 else 7200.0
OUTDIR = sys.argv[2] if len(sys.argv) > 2 else "/out"
PROGRESS_PATH = os.path.join(OUTDIR, "c3-extended-progress.log")
SUMMARY_PATH = os.path.join(OUTDIR, "c3-extended-summary.json")
STOP = threading.Event()
START = time.time()
PING_INTERVAL = float(os.environ.get("C3_PING_SECONDS", "15"))
RECONNECT_INTERVAL = float(os.environ.get("C3_RECONNECT_SECONDS", "300"))
TIMEOUT_AT = float(os.environ.get("C3_TIMEOUT_SECONDS", "600"))
RESTART_AT = float(os.environ.get("C3_RESTART_SECONDS", "1800"))
TIMEOUT_PERIOD = float(os.environ.get("C3_TIMEOUT_PERIOD_SECONDS", "3600"))
RESTART_PERIOD = float(os.environ.get("C3_RESTART_PERIOD_SECONDS", "7200"))
PROGRESS_INTERVAL = float(os.environ.get("C3_PROGRESS_SECONDS", "60"))

COUNTS = {
    "ws_connect": 0,
    "ws_forced_reconnect": 0,
    "ws_errors": 0,
    "ws_requests": 0,
    "ws_responses": 0,
    "ws_notifications": 0,
    "ws_pings_sent": 0,
    "ws_pongs": 0,
    "ws_ping_timeouts": 0,
    "ws_subscribe_errors": 0,
    "http_requests": 0,
    "http_errors": 0,
    "gcode_commands": 0,
    "gcode_errors": 0,
    "timeout_tests": 0,
    "timeout_errors_expected": 0,
    "klipper_restarts_sent": 0,
    "klipper_restarts_recovered": 0,
}
LOCK = threading.Lock()
WS_RTTS = []
HTTP_RTTS = []
ERRORS = []
EVENTS = []
NOTIFY_METHODS = {}
WS_STATE = {"connected": False, "last_error": None, "last_pong_ts": None}
BEGIN_COUNTS = None


def inc(key, n=1):
    with LOCK:
        COUNTS[key] += n


def record_error(kind, exc):
    with LOCK:
        ERRORS.append({"t": time.time() - START, "kind": kind, "error": repr(exc)[:400]})
        if len(ERRORS) > 200:
            del ERRORS[:100]


def record_event(kind, detail):
    with LOCK:
        EVENTS.append({"t": time.time() - START, "kind": kind, "detail": str(detail)[:400]})


def http_raw(method, path, timeout=5.0):
    """Return (status, body bytes, elapsed). Raises on network error."""
    t0 = time.monotonic()
    conn = socket.create_connection((HOST, PORT), timeout=timeout)
    conn.settimeout(timeout)
    req = (f"{method} {path} HTTP/1.0\r\nHost: {HOST}\r\nConnection: close\r\n\r\n").encode()
    conn.sendall(req)
    data = b""
    while True:
        chunk = conn.recv(65536)
        if not chunk:
            break
        data += chunk
    conn.close()
    elapsed = time.monotonic() - t0
    head, _, body = data.partition(b"\r\n\r\n")
    first = head.splitlines()[0] if head else b""
    parts = first.split()
    status = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    return status, body, elapsed


def api_get(path, timeout=5.0, record=True):
    try:
        status, body, elapsed = http_raw("GET", path, timeout)
        if record:
            inc("http_requests")
            with LOCK:
                HTTP_RTTS.append(elapsed)
            if status != 200:
                inc("http_errors")
                record_error("http_status", f"{path} status={status} body={body[:200]!r}")
        return status, body
    except Exception as e:
        if record:
            inc("http_requests")
            inc("http_errors")
            record_error("http", f"{path}: {e!r}")
        raise


def api_post(path, timeout=10.0):
    try:
        status, body, elapsed = http_raw("POST", path, timeout)
        inc("gcode_commands")
        if status != 200:
            inc("gcode_errors")
            record_error("gcode_status", f"{path} status={status} body={body[:200]!r}")
        return status, body
    except Exception as e:
        inc("gcode_commands")
        inc("gcode_errors")
        record_error("gcode", f"{path}: {e!r}")
        return 0, b""


def gcode(command):
    return api_post("/printer/gcode/script?script=" + urllib.parse.quote(command, safe=""))


def get_token():
    status, body, elapsed = http_raw("GET", "/access/oneshot_token", timeout=5)
    if status != 200:
        raise RuntimeError(f"token status {status}: {body[:200]!r}")
    obj = json.loads(body.decode("utf-8", "replace"))
    token = obj.get("result")
    if not token:
        raise RuntimeError(f"token missing: {obj}")
    return token


class WS:
    def __init__(self, token):
        self.sock = socket.create_connection((HOST, PORT), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        path = "/websocket?token=" + token
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {HOST}:{PORT}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode()
        self.sock.sendall(req)
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("WS handshake closed")
            buf += chunk
        head, self.buf = buf.split(b"\r\n\r\n", 1)
        first = head.split(b"\r\n", 1)[0]
        if b" 101 " not in first:
            raise RuntimeError(f"WS handshake failed: {head[:300]!r}")
        self.sock.settimeout(0.1)
        self.pong_count = 0

    def send_frame(self, opcode, payload):
        mask = os.urandom(4)
        hdr = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack("!H", n)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack("!Q", n)
        hdr += mask
        self.sock.sendall(bytes(hdr) + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def send_text(self, text):
        self.send_frame(1, text.encode())

    def send_ping(self):
        self.send_frame(9, b"")

    def _read_exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(max(4096, n - len(self.buf)))
            if not chunk:
                raise ConnectionError("socket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def poll(self, timeout=0.1):
        self.sock.settimeout(timeout)
        try:
            b1, b2 = self._read_exact(2)
        except socket.timeout:
            return None
        opcode = b1 & 0x0F
        masked = b2 & 0x80
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack("!H", self._read_exact(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", self._read_exact(8))[0]
        mask = self._read_exact(4) if masked else None
        payload = self._read_exact(n)
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        if opcode == 9:
            self.send_frame(10, payload)
            return ("ping", payload)
        if opcode == 10:
            return ("pong", payload)
        if opcode == 8:
            raise ConnectionError("WS close frame")
        if opcode == 1:
            return ("text", payload.decode("utf-8", "replace"))
        return (opcode, payload)

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def ws_thread():
    global BEGIN_COUNTS
    ws = None
    last_connect = 0.0
    next_force = 0.0
    next_req = 0.0
    next_ping = 0.0
    ping_sent_at = None
    req_id = 0
    pending = {}
    while not STOP.is_set():
        now = time.monotonic()
        if ws is None:
            try:
                token = get_token()
                ws = WS(token)
                inc("ws_connect")
                last_connect = time.monotonic()
                next_req = last_connect
                next_ping = last_connect + PING_INTERVAL
                next_force = last_connect + RECONNECT_INTERVAL
                ping_sent_at = None
                pending.clear()
                WS_STATE["connected"] = True
                WS_STATE["last_error"] = None
                # Best-effort status subscription; failure is recorded but not fatal.
                sub = {"jsonrpc": "2.0", "method": "printer.objects.subscribe",
                       "params": {"objects": {"print_stats": None, "toolhead": None,
                                              "extruder": None, "heater_bed": None}},
                       "id": "sub-1"}
                ws.send_text(json.dumps(sub))
                inc("ws_requests")
            except Exception as e:
                WS_STATE["connected"] = False
                WS_STATE["last_error"] = repr(e)
                inc("ws_errors")
                record_error("ws_connect", e)
                time.sleep(2)
                continue
        now = time.monotonic()
        try:
            if now >= next_force:
                ws.close()
                ws = None
                inc("ws_forced_reconnect")
                continue
            if now >= next_req:
                req_id += 1
                msg = {"jsonrpc": "2.0", "method": "server.info", "id": req_id}
                ws.send_text(json.dumps(msg))
                pending[req_id] = time.monotonic()
                inc("ws_requests")
                next_req += 1.0
                if next_req < now - 5:
                    next_req = now + 1.0
            if now >= next_ping:
                ws.send_ping()
                inc("ws_pings_sent")
                ping_sent_at = time.monotonic()
                next_ping = now + PING_INTERVAL
            frame = ws.poll(0.1)
            if frame is None:
                if ping_sent_at is not None and time.monotonic() - ping_sent_at > 8.0:
                    inc("ws_ping_timeouts")
                    record_error("ws_ping_timeout", "no pong within 8s")
                    ping_sent_at = None
                    raise TimeoutError("no pong")
                continue
            kind, payload = frame
            if kind == "pong":
                inc("ws_pongs")
                WS_STATE["last_pong_ts"] = time.time()
                ping_sent_at = None
                continue
            if kind == "ping":
                continue
            if kind != "text":
                continue
            try:
                obj = json.loads(payload)
            except Exception:
                continue
            if "id" in obj:
                rid = obj["id"]
                if rid == "sub-1":
                    if "error" in obj:
                        inc("ws_subscribe_errors")
                        record_error("ws_subscribe", obj.get("error"))
                elif isinstance(rid, int) and rid in pending:
                    inc("ws_responses")
                    with LOCK:
                        WS_RTTS.append(time.monotonic() - pending.pop(rid))
            else:
                method = str(obj.get("method"))
                inc("ws_notifications")
                with LOCK:
                    NOTIFY_METHODS[method] = NOTIFY_METHODS.get(method, 0) + 1
                # Server-initiated subscription updates are notifications too.
                if method in ("notify_klippy_disconnect", "notify_klippy_shutdown"):
                    # Do not force a disconnect; the API/WS client should recover naturally.
                    pass
        except Exception as e:
            WS_STATE["connected"] = False
            WS_STATE["last_error"] = repr(e)
            inc("ws_errors")
            record_error("ws", e)
            if ws is not None:
                ws.close()
            ws = None
            time.sleep(2)
    if ws is not None:
        ws.close()


def wait_klippy_recovery(timeout=120.0):
    t0 = time.monotonic()
    last = None
    while time.monotonic() - t0 < timeout and not STOP.is_set():
        try:
            st, body = api_get("/server/info", timeout=5, record=False)
            obj = json.loads(body.decode("utf-8", "replace"))
            res = obj.get("result", {})
            if res.get("klippy_connected") and res.get("klippy_state") == "ready":
                try:
                    st2, body2, _ = http_raw("GET", "/printer/info", timeout=5)
                    obj2 = json.loads(body2.decode("utf-8", "replace"))
                    if obj2.get("result", {}).get("state") == "ready":
                        return True, time.monotonic() - t0
                except Exception as e:
                    last = repr(e)
            last = f"connected={res.get('klippy_connected')} state={res.get('klippy_state')}"
        except Exception as e:
            last = repr(e)
        time.sleep(2)
    return False, last


def http_thread():
    """Repeated HTTP API calls, G-code workload, timeout test, restart test."""
    t0 = time.monotonic()
    next_server = t0
    next_printer = t0 + 0.5
    next_query = t0 + 1.0
    next_work = t0 + 5.0
    next_timeout = t0 + TIMEOUT_AT
    next_restart = t0 + RESTART_AT
    restart_pending = False
    restart_sent_at = None
    workload = [
        "M104 S200",
        "M140 S60",
        "G4 P100",
        "M104 S210",
        "M140 S65",
        "G4 P100",
        "M106 S128",
        "M114",
        "G4 P200",
        "M104 S0",
        "M140 S0",
        "M107",
        "M114",
    ]
    wi = 0
    last_progress = 0.0
    while not STOP.is_set():
        now = time.monotonic()
        try:
            if now >= next_server:
                api_get("/server/info", timeout=5)
                next_server = now + 2.0
            if now >= next_printer:
                api_get("/printer/info", timeout=5)
                next_printer = now + 2.0
            if now >= next_query:
                api_get("/printer/objects/query?extruder&heater_bed&toolhead&print_stats&virtual_sdcard", timeout=5)
                next_query = now + 5.0
            if now >= next_work:
                cmd = workload[wi % len(workload)]
                wi += 1
                gcode(cmd)
                next_work = now + 15.0
            if now >= next_timeout:
                # Deliberately short client timeout: exercises exception handling,
                # then the next normal request must continue to work.
                try:
                    http_raw("GET", "/server/info", timeout=0.00001)
                    # It may occasionally complete if the local service is very fast.
                except Exception:
                    inc("timeout_errors_expected")
                inc("timeout_tests")
                next_timeout = now + TIMEOUT_PERIOD
            if now >= next_restart:
                inc("klipper_restarts_sent")
                gcode("RESTART")
                restart_pending = True
                restart_sent_at = time.monotonic()
                next_restart = now + RESTART_PERIOD
            if restart_pending and time.monotonic() - restart_sent_at > 5:
                ok, detail = wait_klippy_recovery(120.0)
                if ok:
                    inc("klipper_restarts_recovered")
                    record_event("klipper_restart_recovered", f"elapsed={detail}")
                else:
                    record_error("klipper_restart_failed", detail)
                restart_pending = False
            if now - last_progress >= PROGRESS_INTERVAL:
                last_progress = now
                with LOCK:
                    line = {
                        "t": round(now - t0, 1),
                        "ws_connected": WS_STATE["connected"],
                        "counts": dict(COUNTS),
                        "ws_rtt_p50_ms": round(sorted(WS_RTTS)[len(WS_RTTS)//2]*1000, 3) if WS_RTTS else None,
                        "http_rtt_p50_ms": round(sorted(HTTP_RTTS)[len(HTTP_RTTS)//2]*1000, 3) if HTTP_RTTS else None,
                        "errors": len(ERRORS),
                    }
                with open(PROGRESS_PATH, "a") as f:
                    f.write(json.dumps(line) + "\n")
        except Exception as e:
            record_error("http_loop", e)
        time.sleep(0.2)


def write_summary(reason):
    def stats(vals):
        if not vals:
            return None
        s = sorted(vals)
        return {
            "count": len(s),
            "min_ms": round(s[0]*1000, 3),
            "p50_ms": round(s[len(s)//2]*1000, 3),
            "p95_ms": round(s[int(len(s)*0.95)]*1000, 3),
            "max_ms": round(s[-1]*1000, 3),
        }
    with LOCK:
        summary = {
            "start": START,
            "end": time.time(),
            "wall_seconds": round(time.time() - START, 3),
            "duration_requested": DURATION,
            "reason": reason,
            "counts": dict(COUNTS),
            "errors_count": len(ERRORS),
            "errors_sample": ERRORS[-50:],
            "events_count": len(EVENTS),
            "events_sample": EVENTS[-50:],
            "ws_rtt": stats(WS_RTTS),
            "http_rtt": stats(HTTP_RTTS),
            "notification_methods": dict(NOTIFY_METHODS),
            "ws_state": dict(WS_STATE),
        }
    tmp = SUMMARY_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(summary, f, indent=2)
    os.replace(tmp, SUMMARY_PATH)
    return summary


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    with open(PROGRESS_PATH, "a") as f:
        f.write(f"START {time.time()} duration={DURATION} host={HOST}:{PORT}\n")

    # Wait for runtime HTTP readiness before starting traffic.
    ready = False
    for i in range(120):
        if STOP.is_set():
            break
        try:
            st, body, _ = http_raw("GET", "/server/info", timeout=3)
            if os.environ.get("C3_DEBUG"):
                print(f"READINESS_CHECK {i} status={st} body={body[:80]!r}", flush=True)
            if st == 200:
                ready = True
                break
        except Exception as e:
            if os.environ.get("C3_DEBUG"):
                print(f"READINESS_ERROR {i} {e!r}", flush=True)
        time.sleep(2)
    if not ready:
        record_error("startup", "runtime not ready within 240s")
        write_summary("startup_timeout")
        return 2

    def on_signal(signum, frame):
        STOP.set()
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    th_ws = threading.Thread(target=ws_thread, daemon=True)
    th_http = threading.Thread(target=http_thread, daemon=True)
    th_ws.start()
    th_http.start()
    end = time.time() + DURATION
    while time.time() < end and not STOP.is_set():
        time.sleep(1)
    STOP.set()
    th_ws.join(timeout=10)
    th_http.join(timeout=10)
    summary = write_summary("completed" if time.time() >= end else "interrupted")
    with open(PROGRESS_PATH, "a") as f:
        f.write("END " + json.dumps(summary) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
