#!/usr/bin/env python3
"""Phase 0C-4 physical-test monitor and stock-baseline helper.

Runs with the private C3 runtime Python. It is read-only except for status
files under the owned test root. No G-code or printer commands are issued.
"""
import glob
import json
import os
import re
import stat
import subprocess
import sys
import time
import urllib.request

TEST_PORT = 17125
UPDATE_CHECK = "/mnt/UDISK/c3-physical/c3_physical_update_check.sh"
STOCK_PORTS = [7125, 7126, 7127, 7128]
STOCK_UDS_GLOB = "/tmp/klippy_uds*"
MIN_MEM_KB = 524288          # monitor abort 512 MiB
MIN_DISK_KB = 524288         # monitor abort 512 MiB
MAX_GROWTH_KB = 131072       # 128 MiB growth after monitor start
PSI_SOME_ABORT = 50.0
PSI_FULL_ABORT = 20.0
FORBIDDEN_CONFIG = re.compile(
    r"/dev/(?:tty|serial|mmcblk|gpio|can|i2c|spi|mem|kmem)|canbus|by-id")
FORBIDDEN_CMDLINE = re.compile(
    r"/dev/(?:tty|serial|mmcblk|gpio|can|i2c|spi|mem|kmem)|canbus|by-id")
ALLOWED_DEV_PREFIXES = ("/dev/pts/", "/dev/null", "/dev/urandom",
                        "/dev/random", "/dev/ptmx")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def read_text(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def meminfo():
    vals = {}
    for line in read_text("/proc/meminfo").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].endswith(":"):
            try:
                vals[parts[0][:-1]] = int(parts[1])
            except ValueError:
                pass
    return vals


def psi_memory():
    path = "/proc/pressure/memory"
    if not os.path.isfile(path):
        return None
    out = {}
    for line in read_text(path).splitlines():
        parts = line.split()
        if not parts:
            continue
        kind = parts[0]
        vals = {}
        for p in parts[1:]:
            if "=" in p:
                k, v = p.split("=", 1)
                try:
                    vals[k] = float(v)
                except ValueError:
                    pass
        out[kind] = vals
    return out


def http_json(url, timeout=3.0):
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with OPENER.open(req, timeout=timeout) as r:
        raw = r.read(1024 * 1024)
        if r.status != 200:
            raise RuntimeError("HTTP status %s" % r.status)
    return json.loads(raw.decode("utf-8", "replace"))


def test_health(port=TEST_PORT):
    info = http_json("http://127.0.0.1:%d/server/info" % port)
    res = info.get("result", {})
    if not (res.get("klippy_connected") and res.get("klippy_state") == "ready"):
        return False, "server/info not ready: %s" % res.get("klippy_state")
    printer = http_json("http://127.0.0.1:%d/printer/info" % port)
    pres = printer.get("result", {})
    if pres.get("state") != "ready":
        return False, "printer/info state=%s" % pres.get("state")
    return True, "ready"


def starttime(pid):
    try:
        data = read_text("/proc/%d/stat" % int(pid))
        rest = data[data.rfind(")") + 2:].split()
        # Fields after comm: state(3)..; starttime is field 22 -> index 19.
        return rest[19]
    except Exception:
        return None


def cmdline(pid):
    try:
        raw = open("/proc/%d/cmdline" % int(pid), "rb").read()
        return raw.replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except Exception:
        return ""


def pids():
    out = []
    for name in os.listdir("/proc"):
        if name.isdigit():
            out.append(int(name))
    return out


def tcp_entries():
    out = []
    for path in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            lines = read_text(path).splitlines()[1:]
        except Exception:
            continue
        for line in lines:
            p = line.split()
            if len(p) < 10:
                continue
            try:
                addr_hex, port_hex = p[1].rsplit(":", 1)
                port = int(port_hex, 16)
            except Exception:
                continue
            out.append({
                "path": path, "local_hex": addr_hex.upper(), "port": port,
                "state": p[3].upper(), "inode": p[9],
            })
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


def dir_size(root):
    total = 0
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            try:
                if e.is_dir(follow_symlinks=False):
                    stack.append(e.path)
                elif not e.is_symlink():
                    total += e.stat(follow_symlinks=False).st_size
            except OSError:
                pass
    return total


def classify_service(cmd):
    if "moonraker.py" in cmd:
        return "moonraker"
    if "klipper_mcu" in cmd:
        return "mcu"
    if "klippy.py" in cmd:
        return "klipper"
    return None


def snapshot_stock(root):
    services = []
    for pid in pids():
        cmd = cmdline(pid)
        if root in cmd:
            continue
        kind = classify_service(cmd)
        if kind:
            services.append({"kind": kind, "pid": pid,
                             "starttime": starttime(pid), "cmdline": cmd})
    counts = {"moonraker": 0, "klipper": 0, "mcu": 0}
    for s in services:
        counts[s["kind"]] += 1
    failures = []
    if counts["moonraker"] < 4:
        failures.append("expected at least 4 stock moonraker processes, got %d" % counts["moonraker"])
    if counts["klipper"] < 1:
        failures.append("expected at least 1 stock klippy process")
    if counts["mcu"] < 1:
        failures.append("expected at least 1 stock klipper_mcu process")
    listeners = tcp_entries()
    for port in STOCK_PORTS:
        if not any(e["port"] == port and e["state"] == "0A" for e in listeners):
            failures.append("stock port %d is not listening" % port)
    uds = sorted(glob.glob(STOCK_UDS_GLOB))
    if not uds:
        failures.append("no stock /tmp/klippy_uds* socket found")
    for path in uds:
        try:
            if not stat.S_ISSOCK(os.stat(path).st_mode):
                failures.append("stock UDS is not a socket: %s" % path)
        except OSError:
            failures.append("stock UDS missing: %s" % path)
    health = {}
    for port in STOCK_PORTS:
        try:
            obj = http_json("http://127.0.0.1:%d/server/info" % port)
            res = obj.get("result", {})
            health[str(port)] = {"http": 200, "klippy_connected": res.get("klippy_connected"),
                                 "klippy_state": res.get("klippy_state")}
        except Exception as e:
            failures.append("stock port %d HTTP health failed: %r" % (port, e))
            health[str(port)] = {"http": "error", "error": repr(e)}
    if failures:
        for f in failures:
            print("C3-PHYSICAL snapshot failure: " + f, file=sys.stderr)
        return 1
    with open(os.path.join(root, "stock_services.tsv"), "w") as f:
        for s in sorted(services, key=lambda x: x["pid"]):
            f.write("%s\t%d\t%s\t%s\n" % (s["kind"], s["pid"], s["starttime"],
                                           s["cmdline"].replace("\t", " ").replace("\n", " ")))
    with open(os.path.join(root, "stock_uds.txt"), "w") as f:
        for path in uds:
            f.write(path + "\n")
    with open(os.path.join(root, "stock_health.json"), "w") as f:
        json.dump(health, f, indent=2)
    print(json.dumps({"event": "stock_snapshot", "counts": counts,
                      "uds": uds, "health": health}, indent=2))
    return 0


def load_stock(root):
    services = []
    with open(os.path.join(root, "stock_services.tsv")) as f:
        for line in f:
            parts = line.rstrip("\n").split("\t", 3)
            if len(parts) != 4:
                raise RuntimeError("bad stock_services.tsv")
            kind, pid, start, cmd = parts
            services.append({"kind": kind, "pid": int(pid), "starttime": start,
                             "cmdline": cmd})
    uds = [ln.strip() for ln in open(os.path.join(root, "stock_uds.txt")) if ln.strip()]
    return services, uds


def verify_stock(services, uds):
    failures = []
    for s in services:
        p = s["pid"]
        if starttime(p) != s["starttime"] or cmdline(p) != s["cmdline"]:
            failures.append("stock %s pid %d changed or exited" % (s["kind"], p))
    listeners = tcp_entries()
    for port in STOCK_PORTS:
        if not any(e["port"] == port and e["state"] == "0A" for e in listeners):
            failures.append("stock port %d stopped listening" % port)
        try:
            http_json("http://127.0.0.1:%d/server/info" % port)
        except Exception as e:
            failures.append("stock port %d HTTP health failed: %r" % (port, e))
    for path in uds:
        try:
            if not stat.S_ISSOCK(os.stat(path).st_mode):
                failures.append("stock UDS no longer a socket: %s" % path)
        except OSError:
            failures.append("stock UDS disappeared: %s" % path)
    return failures


def read_test_pid(root, name):
    pid = int(read_text(os.path.join(root, name + ".pid")).strip())
    st = read_text(os.path.join(root, name + ".starttime")).strip()
    return pid, st


def verify_test_processes(root):
    failures = []
    out = {}
    for name, needle in (("klipper", "klippy.py"), ("moonraker", "moonraker.py")):
        try:
            pid, st = read_test_pid(root, name)
        except Exception as e:
            failures.append("cannot read %s pid/starttime: %r" % (name, e))
            continue
        cmd = cmdline(pid)
        if starttime(pid) != st or root not in cmd or needle not in cmd:
            failures.append("test %s pid %d identity mismatch" % (name, pid))
        out[name] = pid
    return failures, out


def verify_listener(pid_moonraker):
    failures = []
    entries = [e for e in tcp_entries() if e["port"] == TEST_PORT and e["state"] == "0A"]
    if not entries:
        return ["test port %d has no listener" % TEST_PORT]
    ipv6 = [e for e in entries if e["path"].endswith("tcp6")]
    if ipv6:
        failures.append("test port is also bound on IPv6")
    v4 = [e for e in entries if e["path"].endswith("/tcp")]
    if len(v4) != 1:
        failures.append("expected exactly one IPv4 listener on test port, got %d" % len(v4))
    for e in v4:
        if e["local_hex"] != "0100007F":
            failures.append("test listener is not loopback-only: %s" % e["local_hex"])
    inodes = socket_inodes(pid_moonraker)
    for e in v4:
        if e["inode"] not in inodes:
            failures.append("test listener inode %s not owned by moonraker pid %d" %
                            (e["inode"], pid_moonraker))
    return failures


def verify_hardware(root, pids_to_check):
    failures = []
    for cfg in ("printer.cfg", "moonraker.conf"):
        path = os.path.join(root, "config", cfg)
        try:
            text = read_text(path)
        except Exception as e:
            failures.append("cannot read %s: %r" % (path, e))
            continue
        if FORBIDDEN_CONFIG.search(text):
            failures.append("test config references physical hardware: %s" % cfg)
    for name, pid in pids_to_check.items():
        cmd = cmdline(pid)
        if FORBIDDEN_CMDLINE.search(cmd):
            failures.append("test %s cmdline references physical hardware" % name)
        try:
            for e in os.scandir("/proc/%d/fd" % pid):
                try:
                    t = os.readlink(e.path)
                except OSError:
                    continue
                if t.startswith("/dev/") and not any(t.startswith(p) for p in ALLOWED_DEV_PREFIXES):
                    failures.append("test %s has unexpected device fd: %s" % (name, t))
        except OSError:
            failures.append("cannot inspect fds of test %s pid %d" % (name, pid))
    return failures


def verify_disk(root, baseline_bytes):
    failures = []
    try:
        st = os.statvfs("/mnt/UDISK")
        free_kb = st.f_bavail * st.f_frsize // 1024
    except Exception as e:
        return ["cannot stat /mnt/UDISK: %r" % (e,)], {}
    if free_kb < MIN_DISK_KB:
        failures.append("UDISK free %d kB below monitor threshold %d kB" % (free_kb, MIN_DISK_KB))
    try:
        size = dir_size(root)
    except Exception as e:
        size = 0
        failures.append("cannot measure test directory: %r" % (e,))
    growth_kb = (size - baseline_bytes) // 1024
    if growth_kb > MAX_GROWTH_KB:
        failures.append("test directory grew %d kB beyond monitor limit %d kB" %
                        (growth_kb, MAX_GROWTH_KB))
    return failures, {"free_kb": free_kb, "test_bytes": size, "growth_kb": growth_kb}


def verify_memory():
    failures = []
    info = meminfo()
    avail = info.get("MemAvailable")
    if avail is None:
        failures.append("MemAvailable missing")
    elif avail < MIN_MEM_KB:
        failures.append("MemAvailable %d kB below %d kB" % (avail, MIN_MEM_KB))
    psi = psi_memory()
    result = {"mem_available_kb": avail, "psi": "absent" if psi is None else psi}
    if psi is not None:
        some = psi.get("some", {}).get("avg10", 0.0)
        full = psi.get("full", {}).get("avg10", 0.0)
        if some >= PSI_SOME_ABORT or full >= PSI_FULL_ABORT:
            failures.append("memory PSI high: some=%s full=%s" % (some, full))
    return failures, result


def write_failure(root, reason):
    try:
        with open(os.path.join(root, "MONITOR_FAILURE"), "w") as f:
            f.write(reason + "\n")
    except Exception:
        pass
    print("C3-PHYSICAL MONITOR FAILURE: " + reason, flush=True)


def verify_update_state():
    try:
        p = subprocess.run(["/bin/sh", UPDATE_CHECK], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, timeout=10)
    except Exception as e:
        return ["update-state check failed: %r" % (e,)]
    out = (p.stdout or "").strip()
    if p.returncode != 0:
        return ["update-state safety check (%d): %s" %
                (p.returncode, out or "no output")]
    return []


def check_all(root, stock_services, stock_uds, baseline_bytes):
    failures = []
    failures += verify_update_state()
    mem_fail, mem = verify_memory()
    failures += mem_fail
    failures += verify_stock(stock_services, stock_uds)
    test_fail, test_pids = verify_test_processes(root)
    failures += test_fail
    if "moonraker" in test_pids:
        failures += verify_listener(test_pids["moonraker"])
    failures += verify_hardware(root, test_pids)
    disk_fail, disk = verify_disk(root, baseline_bytes)
    failures += disk_fail
    try:
        ok, detail = test_health()
        if not ok:
            failures.append("test health failed: %s" % detail)
    except Exception as e:
        failures.append("test health exception: %r" % (e,))
    summary = {"epoch": round(time.time(), 3), "mem": mem, "disk": disk,
               "test_pids": test_pids, "failures": failures}
    print("C3-PHYSICAL MONITOR " + json.dumps(summary, sort_keys=True), flush=True)
    return failures


def monitor_mode(root, port=None):
    try:
        stock_services, stock_uds = load_stock(root)
    except Exception as e:
        write_failure(root, "cannot load stock baseline: %r" % (e,))
        return 1
    baseline = os.path.join(root, "MONITOR_READY")
    baseline_bytes = dir_size(root)
    failures = check_all(root, stock_services, stock_uds, baseline_bytes)
    if failures:
        write_failure(root, "; ".join(failures))
        return 1
    with open(baseline, "w") as f:
        f.write("ready\n")
    print("C3-PHYSICAL MONITOR READY", flush=True)
    while True:
        time.sleep(5)
        failures = check_all(root, stock_services, stock_uds, baseline_bytes)
        if failures:
            write_failure(root, "; ".join(failures))
            return 1


def probe_mode(root, port):
    """0=healthy, 1=still starting/not ready, 2=identity/listener conflict."""
    try:
        pid, st = read_test_pid(root, "moonraker")
    except Exception:
        return 2
    cmd = cmdline(pid)
    if starttime(pid) != st or root not in cmd or "moonraker.py" not in cmd:
        return 2
    entries = [e for e in tcp_entries() if e["port"] == port and e["state"] == "0A"]
    if entries:
        failures = verify_listener(pid)
        if failures:
            print("; ".join(failures), file=sys.stderr)
            return 2
    try:
        ok, detail = test_health(port)
    except Exception:
        return 1
    if not ok:
        print(detail, file=sys.stderr)
    return 0 if ok else 1


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "snapshot":
        return snapshot_stock(sys.argv[2])
    if len(sys.argv) >= 3 and sys.argv[1] == "monitor":
        return monitor_mode(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else TEST_PORT)
    if len(sys.argv) >= 4 and sys.argv[1] == "probe":
        return probe_mode(sys.argv[2], int(sys.argv[3]))
    if len(sys.argv) >= 2 and sys.argv[1] == "health":
        port = int(sys.argv[2]) if len(sys.argv) > 2 else TEST_PORT
        try:
            ok, detail = test_health(port)
        except Exception as e:
            print("health failure: %r" % (e,), file=sys.stderr)
            return 1
        print("health ok" if ok else "health failed: " + detail)
        return 0 if ok else 1
    print("usage: c3_physical_monitor.py snapshot ROOT | monitor ROOT [PORT] | health [PORT]",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
