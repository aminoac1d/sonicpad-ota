import socket
import sys
import time

def uptime():
    try:
        with open("/proc/uptime") as f:
            return float(f.read().split()[0])
    except Exception:
        return -1.0

limit = float(sys.argv[1]) if len(sys.argv) > 1 else 1800.0
t0 = time.monotonic()
u0 = uptime()
last_report = -1e9
last_err = None
while True:
    elapsed = time.monotonic() - t0
    try:
        s = socket.create_connection(("127.0.0.1", 7125), 3)
        s.settimeout(5)
        s.sendall(b"GET /server/info HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
        data = s.recv(4096)
        s.close()
        print(f"READY_AT elapsed={elapsed:.3f}s uptime={uptime():.3f}s response={data[:300]!r}", flush=True)
        sys.exit(0)
    except Exception as e:
        last_err = repr(e)
    if elapsed - last_report >= 15:
        print(f"WAITING elapsed={elapsed:.1f}s uptime={uptime():.1f}s last_error={last_err}", flush=True)
        last_report = elapsed
    if elapsed >= limit:
        print(f"TIMEOUT elapsed={elapsed:.1f}s uptime={uptime():.1f}s last_error={last_err}", flush=True)
        sys.exit(2)
    time.sleep(2)
