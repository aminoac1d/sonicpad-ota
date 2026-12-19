import socket
import time

def http(path, method="GET"):
    req = f"{method} {path} HTTP/1.0\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n".encode()
    t0 = time.monotonic()
    s = socket.create_connection(("127.0.0.1", 7125), 5)
    s.settimeout(20)
    s.sendall(req)
    data = b""
    while True:
        chunk = s.recv(8192)
        if not chunk:
            break
        data += chunk
    s.close()
    elapsed = time.monotonic() - t0
    head, _, body = data.partition(b"\r\n\r\n")
    print(f"HTTP {method} {path} elapsed={elapsed:.3f}s status={head.splitlines()[0] if head else b''!r} body={body[:1500]!r}", flush=True)

for path in [
    "/server/info",
    "/printer/info",
    "/printer/objects/list",
    "/server/gcode_store?count=5",
    "/access/oneshot_token",
]:
    try:
        http(path)
    except Exception as e:
        print(f"HTTP GET {path} ERROR {e!r}", flush=True)
try:
    http("/printer/gcode/script?script=G4%20P100", "POST")
except Exception as e:
    print(f"HTTP POST gcode ERROR {e!r}", flush=True)
try:
    http("/printer/objects/query?extruder&heater_bed&toolhead")
except Exception as e:
    print(f"HTTP query ERROR {e!r}", flush=True)
