#!/usr/bin/env python3
"""Minimal dependency-free Moonraker WebSocket stability/timing probe.

Usage: python3 c2_ws_probe.py [duration_seconds] [out_json]
Connects to 127.0.0.1:7125/websocket with a one-shot token (as the vendor
frontend does), sends JSON-RPC requests, and records responses/notifications
and round-trip times.
"""
import base64, hashlib, json, os, socket, struct, sys, time, urllib.request

HOST, PORT = "127.0.0.1", 7125

class WS:
    def __init__(self, path):
        self.sock = socket.create_connection((HOST, PORT), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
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
                raise RuntimeError("WebSocket handshake: connection closed")
            buf += chunk
        head, self.buf = buf.split(b"\r\n\r\n", 1)
        first = head.split(b"\r\n", 1)[0]
        if b" 101 " not in first:
            raise RuntimeError("WebSocket handshake failed: %r" % head[:300])
        self.sock.settimeout(0.1)

    def send_text(self, text):
        data = text.encode()
        mask = os.urandom(4)
        hdr = bytearray([0x81])
        n = len(data)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack("!H", n)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack("!Q", n)
        hdr += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(hdr) + masked)

    def _read_exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(max(4096, n - len(self.buf)))
            if not chunk:
                raise ConnectionError("closed while reading")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv_frame(self):
        b1, b2 = self._read_exact(2)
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
        return opcode, payload

    def poll(self):
        try:
            op, payload = self.recv_frame()
        except socket.timeout:
            return None
        except (ConnectionError, OSError) as e:
            raise
        if op == 0x9:  # ping -> pong
            self._send_control(0xA, payload)
            return ("ping", payload)
        if op == 0x8:
            raise ConnectionError("close frame: %r" % payload)
        if op == 0x1:
            return ("text", payload.decode("utf-8", "replace"))
        return ("op%02x" % op, payload)

    def _send_control(self, opcode, payload):
        mask = os.urandom(4)
        hdr = bytes([0x80 | opcode, 0x80 | len(payload)]) + mask
        self.sock.sendall(hdr + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass

def main():
    duration = float(sys.argv[1]) if len(sys.argv) > 1 else 10.0
    outpath = sys.argv[2] if len(sys.argv) > 2 else None
    result = {"start": time.time(), "duration": duration, "responses": [], "notifications": [], "errors": []}
    token = None
    try:
        tok = json.load(urllib.request.urlopen(f"http://{HOST}:{PORT}/access/oneshot_token", timeout=5))
        token = tok.get("result")
    except Exception as e:
        result["errors"].append("token: %r" % (e,))
    path = "/websocket" + ("?token=" + token if token else "")
    ws = WS(path)
    result["handshake"] = "ok"
    # prime with initial requests
    requests = {
        1: {"jsonrpc": "2.0", "method": "server.info", "id": 1},
        2: {"jsonrpc": "2.0", "method": "printer.info", "id": 2},
        3: {"jsonrpc": "2.0", "method": "printer.objects.list", "id": 3},
        4: {"jsonrpc": "2.0", "method": "server.config", "id": 4},
    }
    for m in requests.values():
        ws.send_text(json.dumps(m))
    sent = {1: time.monotonic(), 2: time.monotonic(), 3: time.monotonic(), 4: time.monotonic()}
    next_id = 5
    next_send = time.monotonic() + 0.25
    end = time.monotonic() + duration
    last_proc = None
    while time.monotonic() < end:
        now = time.monotonic()
        if now >= next_send:
            mid = next_id
            next_id += 1
            msg = {"jsonrpc": "2.0", "method": "server.info", "id": mid}
            ws.send_text(json.dumps(msg))
            sent[mid] = time.monotonic()
            next_send += 0.25
        try:
            frame = ws.poll()
        except Exception as e:
            result["errors"].append("poll: %r" % (e,))
            break
        if frame is None:
            continue
        kind, payload = frame
        if kind == "ping":
            continue
        if kind != "text":
            result["notifications"].append({"t": time.time(), "method": "frame:" + kind})
            continue
        try:
            obj = json.loads(payload)
        except Exception:
            result["notifications"].append({"t": time.time(), "raw": payload[:500]})
            continue
        if "id" in obj:
            t0 = sent.get(obj["id"])
            rtt = (time.monotonic() - t0) if t0 else None
            result["responses"].append({"t": time.time(), "id": obj["id"], "rtt": rtt,
                                        "result_keys": list((obj.get("result") or {}).keys())[:8] if isinstance(obj.get("result"), dict) else None,
                                        "error": obj.get("error")})
        else:
            method = obj.get("method")
            item = {"t": time.time(), "method": method}
            if method == "notify_proc_stat_update":
                if last_proc is not None:
                    item["delta"] = time.time() - last_proc
                last_proc = time.time()
            result["notifications"].append(item)
    result["end"] = time.time()
    result["wall"] = result["end"] - result["start"]
    result["response_count"] = len(result["responses"])
    rtts = sorted(r["rtt"] for r in result["responses"] if r["rtt"] is not None)
    if rtts:
        result["rtt_ms"] = {"min": rtts[0]*1000, "p50": rtts[len(rtts)//2]*1000, "p95": rtts[int(len(rtts)*0.95)]*1000, "max": rtts[-1]*1000}
    result["method_counts"] = {}
    for n in result["notifications"]:
        k = str(n.get("method"))
        result["method_counts"][k] = result["method_counts"].get(k, 0) + 1
    ws.close()
    if outpath:
        with open(outpath, "w") as f:
            json.dump(result, f, indent=2)
    print(json.dumps({k: result[k] for k in ("handshake", "duration", "wall", "response_count", "rtt_ms", "method_counts", "errors")}, indent=2))

if __name__ == "__main__":
    main()
