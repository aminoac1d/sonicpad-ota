#!/usr/bin/env python3
"""Read-only remote probe for the Phase 0C-5 workstation monitor.

Runs on the device with the vendor Python 3.7; emits one JSON object to stdout.
It never writes to the device and never sends G-code. It reads stock/test HTTP
status, test WebSocket read-only RPC, /proc identities/RSS/CPU, storage, memory,
load, update activity, listener ownership, and optionally log snapshots.
"""
import base64
import glob
import json
import os
import socket
import stat
import struct
import subprocess
import sys
import time
import urllib.request

TEST_ROOT = "/mnt/UDISK/.c3-physical-test"
TEST_PORT = 17125
STOCK_PORTS = [7125, 7126, 7127, 7128]
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def read_text(path, limit=262144):
    try:
        with open(path, "rb") as f:
            data = f.read(limit)
        return data.decode("utf-8", "replace")
    except Exception:
        return None


def meminfo():
    vals = {}
    for line in (read_text("/proc/meminfo") or "").splitlines():
        p = line.split()
        if len(p) >= 2 and p[0].endswith(":"):
            try:
                vals[p[0][:-1]] = int(p[1])
            except ValueError:
                pass
    return vals


def loadavg():
    try:
        return read_text("/proc/loadavg", 200).strip()
    except Exception:
        return None


def disk():
    try:
        st = os.statvfs("/mnt/UDISK")
        return {"free_kb": st.f_bavail * st.f_frsize // 1024,
                "total_kb": st.f_blocks * st.f_frsize // 1024}
    except Exception as e:
        return {"error": repr(e)}


def proc_stat(pid):
    try:
        data = read_text("/proc/%d/stat" % int(pid), 4096)
        rest = data[data.rfind(")") + 2:].split()
        return {"state": rest[0], "ppid": int(rest[1]),
                "utime": int(rest[11]), "stime": int(rest[12]),
                "starttime": rest[19], "rss_pages": int(rest[21])}
    except Exception:
        return None


def rss_kb(pid):
    txt = read_text("/proc/%d/status" % int(pid), 65536) or ""
    for line in txt.splitlines():
        if line.startswith("VmRSS:"):
            try:
                return int(line.split()[1])
            except Exception:
                pass
    return None


def cmdline(pid):
    try:
        raw = open("/proc/%d/cmdline" % int(pid), "rb").read(8192)
        return raw.replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except Exception:
        return ""


def exe(pid):
    try:
        return os.readlink("/proc/%d/exe" % int(pid))
    except Exception:
        return None


def pid_list():
    out = []
    for n in os.listdir("/proc"):
        if n.isdigit():
            out.append(int(n))
    return out


def classify_stock(cmd):
    if "moonraker.py" in cmd:
        return "moonraker"
    if "klipper_mcu" in cmd:
        return "mcu"
    if "klippy.py" in cmd:
        return "klipper"
    return None


def stock_processes():
    out = []
    for p in pid_list():
        c = cmdline(p)
        if TEST_ROOT in c:
            continue
        k = classify_stock(c)
        if k:
            st = proc_stat(p)
            out.append({"kind": k, "pid": p, "starttime": st["starttime"] if st else None,
                        "cmdline": c})
    return sorted(out, key=lambda x: x["pid"])


def tcp_entries():
    out = []
    for path in ("/proc/net/tcp", "/proc/net/tcp6"):
        txt = read_text(path, 262144) or ""
        for line in txt.splitlines()[1:]:
            p = line.split()
            if len(p) < 10:
                continue
            try:
                addr_hex, port_hex = p[1].rsplit(":", 1)
                port = int(port_hex, 16)
            except Exception:
                continue
            out.append({"path": path, "local_hex": addr_hex.upper(),
                        "port": port, "state": p[3].upper(), "inode": p[9]})
    return out


def socket_inodes(pid):
    out = set()
    try:
        for e in os.scandir("/proc/%d/fd" % int(pid)):
            try:
                t = os.readlink(e.path)
            except OSError:
                continue
            if t.startswith("socket:[") and t.endswith("]"):
                out.add(t[8:-1])
    except OSError:
        pass
    return out


def http_json(port, path, timeout=3.0):
    try:
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path),
                                     headers={"Accept": "application/json"})
        with OPENER.open(req, timeout=timeout) as r:
            raw = r.read(1048576)
            if r.status != 200:
                return {"http": r.status}
        return {"http": 200, "json": json.loads(raw.decode("utf-8", "replace"))}
    except Exception as e:
        return {"http": "error", "error": repr(e)}


def listener_state():
    entries = [e for e in tcp_entries() if e["port"] == TEST_PORT and e["state"] == "0A"]
    stock = {}
    for port in STOCK_PORTS:
        stock[str(port)] = any(e["port"] == port and e["state"] == "0A" for e in tcp_entries())
    out = {"test": entries, "stock_listening": stock}
    pid_file = os.path.join(TEST_ROOT, "moonraker.pid")
    try:
        mpid = int((read_text(pid_file) or "").strip())
        inodes = socket_inodes(mpid)
        out["moonraker_pid"] = mpid
        out["loopback_ok"] = bool(entries) and all(
            e["path"].endswith("/tcp") and e["local_hex"] == "0100007F" for e in entries)
        out["owned_ok"] = bool(entries) and all(e["inode"] in inodes for e in entries)
    except Exception:
        out["loopback_ok"] = False
        out["owned_ok"] = False
    return out


def test_processes():
    out = {}
    for name in ("klipper", "moonraker", "monitor"):
        try:
            pid = int((read_text(os.path.join(TEST_ROOT, name + ".pid")) or "").strip())
            st = (read_text(os.path.join(TEST_ROOT, name + ".starttime")) or "").strip()
            ps = proc_stat(pid)
            out[name] = {"pid": pid, "starttime_recorded": st,
                         "starttime_now": ps["starttime"] if ps else None,
                         "state": ps["state"] if ps else None,
                         "utime": ps["utime"] if ps else None,
                         "stime": ps["stime"] if ps else None,
                         "rss_kb": rss_kb(pid), "cmdline": cmdline(pid)}
        except Exception:
            out[name] = None
    return out


def update_state():
    procs = []
    for p in pid_list():
        c = cmdline(p)
        if any(x in c for x in ("swupdate", "ota-burn", "sysupgrade")):
            procs.append({"pid": p, "cmdline": c, "exe": exe(p)})
    fw = {}
    try:
        raw = subprocess.check_output(["/sbin/fw_printenv"], stderr=subprocess.STDOUT, timeout=5).decode("utf-8", "replace")
        for line in raw.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                if k in ("swu_mode", "swu_software", "swu_param", "swu_next", "swu_version"):
                    fw[k] = v
        fw_ok = True
    except Exception as e:
        fw_ok = False
        fw["error"] = repr(e)
    markers = {}
    for p in ("/tmp/upgrade.json", "/tmp/swupdate_param_file"):
        markers[p] = os.path.exists(p) or os.path.islink(p)
    return {"processes": procs, "fw_env": fw, "fw_read_ok": fw_ok, "markers": markers}


def ws_query(timeout=4.0):
    s = None
    try:
        s = socket.create_connection(("127.0.0.1", TEST_PORT), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET /websocket HTTP/1.1\r\n"
               "Host: 127.0.0.1:%d\r\n"
               "Upgrade: websocket\r\n"
               "Connection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\n"
               "Sec-WebSocket-Version: 13\r\n\r\n") % (TEST_PORT, key)
        s.sendall(req.encode())
        buf = [b""]
        while b"\r\n\r\n" not in buf[0]:
            chunk = s.recv(4096)
            if not chunk:
                raise RuntimeError("EOF before websocket upgrade")
            buf[0] += chunk
        head, rest = buf[0].split(b"\r\n\r\n", 1)
        buf[0] = rest
        status_line = head.split(b"\r\n", 1)[0]
        if b" 101 " not in status_line:
            raise RuntimeError("websocket upgrade status: %r" % status_line)

        def read_exact(n):
            while len(buf[0]) < n:
                chunk = s.recv(4096)
                if not chunk:
                    raise RuntimeError("EOF in websocket frame")
                buf[0] += chunk
            data = buf[0][:n]
            buf[0] = buf[0][n:]
            return data

        def send_text(text):
            data = text.encode()
            mask = os.urandom(4)
            ln = len(data)
            if ln < 126:
                hdr = bytes([0x81, 0x80 | ln])
            elif ln < 65536:
                hdr = bytes([0x81, 0x80 | 126]) + struct.pack("!H", ln)
            else:
                hdr = bytes([0x81, 0x80 | 127]) + struct.pack("!Q", ln)
            s.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

        send_text('{"jsonrpc":"2.0","id":1,"method":"server.info"}')
        reply = None
        for _ in range(8):
            b1, b2 = read_exact(2)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            ln = b2 & 0x7F
            if ln == 126:
                ln = struct.unpack("!H", read_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack("!Q", read_exact(8))[0]
            mask = read_exact(4) if masked else None
            payload = read_exact(ln)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 1:
                try:
                    msg = json.loads(payload.decode("utf-8", "replace"))
                except Exception:
                    continue
                if msg.get("id") == 1:
                    reply = msg
                    break
        try:
            s.sendall(bytes([0x88, 0x80]) + os.urandom(4))
        except Exception:
            pass
        return {"ok": reply is not None, "reply": reply}
    except Exception as e:
        return {"ok": False, "error": repr(e)}
    finally:
        if s is not None:
            try:
                s.close()
            except Exception:
                pass


def clock_probe():
    root = os.path.join(TEST_ROOT, "runtime", "sonicpad-runtime")
    py = os.path.join(root, "python", "bin", "python3.12")
    guard = os.path.join(root, "site", "guard")
    if not os.path.isfile(py) or not os.path.isdir(guard):
        return {"available": False}
    code = (
        "import sys,json,time,asyncio\n"
        "info=time.get_clock_info('monotonic')\n"
        "try:\n"
        "    raw=time.clock_getres(time.CLOCK_MONOTONIC)\n"
        "except Exception as e:\n"
        "    raw='ERR:'+repr(e)\n"
        "loop=asyncio.new_event_loop()\n"
        "try:\n"
        "    ar=getattr(loop,'_clock_resolution',None)\n"
        "finally:\n"
        "    loop.close()\n"
        "print(json.dumps({'python':sys.version.split()[0],'executable':sys.executable,"
        "'monotonic_resolution':info.resolution,'raw_clock_getres':raw,"
        "'asyncio_clock_resolution':ar,'implementation':getattr(sys,'implementation',None) and sys.implementation.name}))\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = guard
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        out = subprocess.check_output([py, "-B", "-c", code], env=env,
                                      stderr=subprocess.STDOUT, timeout=10).decode("utf-8", "replace")
        return {"available": True, "output": out.strip()}
    except Exception as e:
        return {"available": True, "error": repr(e)}


def config_check():
    out = {}
    for name in ("printer.cfg", "moonraker.conf"):
        txt = read_text(os.path.join(TEST_ROOT, "config", name), 262144) or ""
        out[name] = {"read": bool(txt),
                     "forbidden_hardware": any(x in txt for x in (
                         "/dev/tty", "/dev/serial", "/dev/mmcblk", "/dev/gpio",
                         "/dev/can", "/dev/i2c", "/dev/spi", "canbus"))}
    return out


def log_snapshot():
    names = ["data/klipper.log", "data/klipper.out", "data/moonraker.log",
             "logs/monitor.log", "logs/klipper.stdout", "logs/moonraker.stdout",
             "stock_services.tsv", "stock_health.json", "STATUS", "MONITOR_READY",
             "MONITOR_FAILURE"]
    out = {}
    for n in names:
        t = read_text(os.path.join(TEST_ROOT, n), 524288)
        if t is not None:
            out[n] = t
    return out


def main():
    include_logs = "--logs" in sys.argv[1:]
    sample = {"time": time.time(),
              "clk_tck": os.sysconf("SC_CLK_TCK"),
              "memory": meminfo(),
              "loadavg": loadavg(),
              "disk": disk(),
              "stock": {"processes": stock_processes(),
                        "http": {"%d" % p: http_json(p, "/server/info") for p in STOCK_PORTS}},
              "update": update_state(),
              "test": {"root_exists": os.path.isdir(TEST_ROOT),
                       "processes": test_processes(),
                       "http_server": http_json(TEST_PORT, "/server/info") if os.path.isdir(TEST_ROOT) else None,
                       "http_printer": http_json(TEST_PORT, "/printer/info") if os.path.isdir(TEST_ROOT) else None,
                       "listener": listener_state() if os.path.isdir(TEST_ROOT) else None,
                       "ws": ws_query() if os.path.isdir(TEST_ROOT) else None,
                       "clock": clock_probe() if os.path.isdir(TEST_ROOT) else None,
                       "config": config_check() if os.path.isdir(TEST_ROOT) else None}}
    if include_logs:
        sample["logs"] = log_snapshot()
    print(json.dumps(sample, sort_keys=True))


if __name__ == "__main__":
    main()
