#!/usr/bin/env python3
"""Isolated Phase 3E routing-proxy RSS benchmark (loopback only, no device access).

Reproduces the target ARM64 CPython 3.12.16 routing proxy inside the
disposable RC2 chroot under qemu-aarch64 binfmt, sends sequential HTTP/1.1
requests with one fresh connection each, and samples VmRSS/Threads.  The
published Phase 3E artifact (artifacts/phase3e/proxy-rss-benchmark.json) used
--proxy old (RC2 ThreadingHTTPServer) and --proxy new (pooled RC3 code).
It never touches a device, USB, printer or external network.
"""
import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CHROOT = "/root/phase3d-build/test-boot"
PY_TARGET = "/mnt/UDISK/sonicpad/current/python/bin/python3.12"


class Upstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a):
        pass
    def do_GET(self):
        body = json.dumps({"code": "0000", "data": {"unchanged": True, "pad": "x" * 120}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0") or "0")
        if n:
            self.rfile.read(n)
        self.do_GET()


def rss_kb(pid):
    for line in open("/proc/%d/status" % pid):
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    return None


def threads(pid):
    for line in open("/proc/%d/status" % pid):
        if line.startswith("Threads:"):
            return int(line.split()[1])
    return None


def wait_port(port, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return True
        except OSError:
            time.sleep(0.1)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proxy", choices=["old", "new"], default="old")
    ap.add_argument("--requests", type=int, default=300)
    ap.add_argument("--delay", type=float, default=0.0)
    ap.add_argument("--result", required=True)
    ap.add_argument("--chroot", default=CHROOT)
    args = ap.parse_args()
    up = ThreadingHTTPServer(("127.0.0.1", 18004), Upstream)
    up.daemon_threads = True
    threading.Thread(target=up.serve_forever, daemon=True).start()
    env = dict(os.environ)
    port = 18005
    if args.proxy == "old":
        env["PYTHONPATH"] = "/mnt/UDISK/sonicpad/current/builder"
    else:
        env["PYTHONPATH"] = "/tmp/phase3e-rss"
    cmd = ["chroot", args.chroot, "/usr/bin/env",
           "HOME=/root", "PYTHONPATH=" + env["PYTHONPATH"],
           "LD_LIBRARY_PATH=/mnt/UDISK/sonicpad/current/lib:/lib:/usr/lib",
           PY_TARGET, "-m", "mcu_builder.routing_proxy",
           "--port", str(port), "--upstream", "http://127.0.0.1:18004"]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    out = {"proxy": args.proxy, "requests": args.requests, "delay": args.delay,
           "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "samples": []}
    try:
        if not wait_port(port, 20):
            raise RuntimeError("proxy did not start (pid %d)" % proc.pid)
        time.sleep(1.0)
        out["samples"].append({"n": 0, "rss_kb": rss_kb(proc.pid), "threads": threads(proc.pid)})
        for i in range(1, args.requests + 1):
            s = socket.create_connection(("127.0.0.1", port), timeout=10)
            req = ("GET /settings/machine_info/?method=get_brain_info HTTP/1.1\r\n"
                   "Host: 127.0.0.1:%d\r\nConnection: close\r\n\r\n" % port)
            s.sendall(req.encode())
            chunks = []
            while True:
                data = s.recv(65536)
                if not data:
                    break
                chunks.append(data)
            s.close()
            if b"200 OK" not in b"".join(chunks)[:100]:
                raise RuntimeError("request %d failed" % i)
            if i % 10 == 0 or i == args.requests:
                out["samples"].append({"n": i, "rss_kb": rss_kb(proc.pid),
                                       "threads": threads(proc.pid)})
                if i % 50 == 0:
                    print("REQ %d RSS_KB %s THREADS %s" %
                          (i, rss_kb(proc.pid), threads(proc.pid)), flush=True)
            if args.delay:
                time.sleep(args.delay)
        out["ok"] = True
    except Exception as ex:
        out["ok"] = False
        out["error"] = str(ex)
    finally:
        try:
            proc.send_signal(signal.SIGTERM)
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        out["ended"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with open(args.result, "w") as f:
            json.dump(out, f, indent=2)
        up.shutdown()
        up.server_close()
        print("RESULT", args.result, "ok=", out.get("ok"), "error=", out.get("error"),
              "first=", out["samples"][0] if out["samples"] else None,
              "last=", out["samples"][-1] if out["samples"] else None, flush=True)
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
