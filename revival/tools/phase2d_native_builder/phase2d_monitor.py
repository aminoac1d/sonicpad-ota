#!/usr/bin/env python3
"""Continuous safety monitor for the Phase 2D native MCU builder.

Runs under the vendor Python 3.7 bootstrap (private Python is not available
until the staged runtime has been extracted). It reuses the independently
reviewed Phase 0C-5 stock/update/hardware safety rules and adds monotonic
scheduling, thermal trip-point handling and owned-root-aware process checks.
It performs no flashing, printer command, service change or external network
request. All HTTP calls are loopback-only.
"""
import glob
import json
import os
import re
import socket
import stat
import subprocess
import sys
import threading
import time
import urllib.request

STOCK_PORTS = [7125, 7126, 7127, 7128]
STOCK_UDS_GLOB = "/tmp/klippy_uds*"
MIN_MEM_KB = 524288          # 512 MiB available
MIN_DISK_KB = 524288         # 512 MiB free on UDISK
MAX_ROOT_GROWTH_KB = 786432  # 768 MiB owned-root growth allowed
MIN_PSI_SOME = 50.0
MIN_PSI_FULL = 20.0
DEFAULT_THERMAL_LIMIT_C = 80.0
MAX_SCHEDULE_DELAY_S = 20.0
ALLOWED_DEV_PREFIXES = ("/dev/pts/", "/dev/null", "/dev/urandom",
                        "/dev/random", "/dev/ptmx")
FORBIDDEN_HARDWARE = re.compile(
    r"/dev/(?:tty|serial|mmcblk|gpio|can|i2c|spi|mem|kmem)|canbus|by-id|"
    r"dfu-util|st-flash|avrdude|bossac|flash_usb")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class MonitorError(Exception):
    pass


def read_text(path, limit=262144):
    with open(path, "rb") as f:
        return f.read(limit).decode("utf-8", "replace")


def meminfo(path="/proc/meminfo"):
    vals = {}
    for line in read_text(path).splitlines():
        p = line.split()
        if len(p) >= 2 and p[0].endswith(":"):
            try:
                vals[p[0][:-1]] = int(p[1])
            except ValueError:
                pass
    return vals


def psi_memory(path="/proc/pressure/memory"):
    if not os.path.isfile(path):
        return None
    out = {}
    for line in read_text(path).splitlines():
        p = line.split()
        if not p:
            continue
        vals = {}
        for x in p[1:]:
            if "=" in x:
                k, v = x.split("=", 1)
                try:
                    vals[k] = float(v)
                except ValueError:
                    pass
        out[p[0]] = vals
    return out


def http_json(port, path, timeout=2.0):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path),
                                 headers={"Accept": "application/json"})
    with OPENER.open(req, timeout=timeout) as r:
        raw = r.read(1048576)
        if r.status != 200:
            raise RuntimeError("HTTP status %s" % r.status)
    return json.loads(raw.decode("utf-8", "replace"))


def proc_stat(pid):
    try:
        data = read_text("/proc/%d/stat" % int(pid), 4096)
        rest = data[data.rfind(")") + 2:].split()
        return {"state": rest[0], "ppid": int(rest[1]), "pgrp": int(rest[2]),
                "starttime": rest[19], "utime": int(rest[11]),
                "stime": int(rest[12])}
    except Exception:
        return None


def cmdline(pid):
    try:
        raw = open("/proc/%d/cmdline" % int(pid), "rb").read(32768)
        return raw.replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except Exception:
        return ""


def pids():
    return [int(n) for n in os.listdir("/proc") if n.isdigit()]


def classify_stock(cmd):
    if "moonraker.py" in cmd:
        return "moonraker"
    if "klipper_mcu" in cmd:
        return "mcu"
    if "klippy.py" in cmd:
        return "klipper"
    return None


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
            out.append({"port": port, "state": p[3].upper(), "local_hex": addr_hex.upper(),
                        "inode": p[9]})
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


def stock_processes(owned_root):
    out = []
    for pid in pids():
        if not _same_root(pid):
            continue
        cmd = cmdline(pid)
        if owned_root and owned_root in cmd:
            continue
        kind = classify_stock(cmd)
        if kind:
            st = proc_stat(pid)
            out.append({"kind": kind, "pid": pid, "cmdline": cmd,
                        "starttime": st["starttime"] if st else None})
    return sorted(out, key=lambda x: x["pid"])


def public_stock_state():
    out = {}
    for port in STOCK_PORTS:
        info = http_json(port, "/server/info")
        res = info.get("result", {})
        out[str(port)] = {"klippy_connected": res.get("klippy_connected"),
                          "klippy_state": res.get("klippy_state")}
    return out


def print_state(port, stock_state):
    """Return (active, detail). printing/paused is unsafe; unknown while ready
    is a monitoring failure; unknown while disconnected/error is recorded as
    non-printing (the stock baseline may be disconnected)."""
    state = stock_state.get(str(port), {})
    if not state.get("klippy_connected"):
        return False, {"connected": False, "state": None, "source": "server_info_disconnected"}
    try:
        obj = http_json(port, "/printer/objects/query?print_stats")
        ps = ((obj.get("result") or {}).get("status") or {}).get("print_stats") or {}
        s = ps.get("state")
        if s in ("printing", "paused"):
            return True, {"connected": True, "state": s, "source": "print_stats"}
        return False, {"connected": True, "state": s, "source": "print_stats"}
    except Exception as e:
        if state.get("klippy_state") == "ready":
            raise MonitorError("printer %d print_stats unavailable while klippy ready: %r" % (port, e))
        return False, {"connected": True, "state": None, "source": "print_stats_unavailable_nonready",
                       "error": repr(e), "klippy_state": state.get("klippy_state")}


def thermal_readings(thermal_root="/sys/class/thermal", hwmon_root="/sys/class/hwmon"):
    temps = {}
    limits = {}
    for zone in glob.glob(os.path.join(thermal_root, "thermal_zone*")):
        name = os.path.basename(zone)
        tfile = os.path.join(zone, "temp")
        try:
            v = int(read_text(tfile, 128).strip())
            temps["%s/%s" % (name, "temp")] = v / 1000.0 if v > 1000 else float(v)
        except Exception:
            pass
        for tp in glob.glob(os.path.join(zone, "trip_point_*_temp")):
            try:
                v = int(read_text(tp, 128).strip())
                val = v / 1000.0 if v > 1000 else float(v)
                if val > 0:
                    limits["%s/%s" % (name, os.path.basename(tp))] = val
            except Exception:
                pass
    for dev in glob.glob(os.path.join(hwmon_root, "hwmon*")):
        name = os.path.basename(dev)
        for f in glob.glob(os.path.join(dev, "temp*_input")):
            try:
                v = int(read_text(f, 128).strip())
                temps["%s/%s" % (name, os.path.basename(f))] = v / 1000.0 if v > 1000 else float(v)
            except Exception:
                pass
    return temps, limits


def update_command(update_script, fw_printenv, state_dir, proc_root="/proc"):
    # The reviewed Phase 0C-5 script is invoked with explicit paths so the
    # offline rehearsal can substitute fixtures. The script skips its own PID
    # (its argv contains the watcher path), so it never classifies itself as
    # an active updater.
    return ["/bin/sh", update_script, proc_root, "/sbin/swupdate-progress",
            fw_printenv, state_dir]


def verify_update_state(update_script, fw_printenv, state_dir, proc_root="/proc"):
    p = subprocess.run(update_command(update_script, fw_printenv, state_dir, proc_root),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, timeout=30)
    out = (p.stdout or "").strip()
    if p.returncode != 0:
        raise MonitorError("update-state safety check (%d): %s" %
                           (p.returncode, out or "no output"))
    return out


def device_fds(pid):
    """Return sorted physical /dev targets held by a process (all /dev targets)."""
    out = set()
    try:
        fds = list(os.scandir("/proc/%d/fd" % pid))
    except OSError:
        return []
    for e in fds:
        try:
            target = os.readlink(e.path)
        except OSError:
            continue
        if target.startswith("/dev/"):
            out.add(target)
    return sorted(out)


def hardware_snapshot():
    """Capture the stock device-open baseline once the monitor starts.

    The real SonicPad has stock processes (console, udev, Qt, MCU, watchdog,
    ...) which legitimately hold /dev nodes.  Physical-access safety must
    therefore flag *new* access relative to that captured baseline, not the
    pre-existing stock nodes themselves.
    """
    out = {}
    for pid in pids():
        if not _same_root(pid):
            continue
        fds = device_fds(pid)
        if not fds:
            continue
        st = proc_stat(pid)
        out[str(pid)] = {"starttime": st["starttime"] if st else None,
                         "cmd": cmdline(pid)[:240], "fds": fds}
    return out


def _same_root(pid):
    try:
        a = os.stat("/proc/%d/root" % int(pid))
        b = os.stat("/")
        return a.st_dev == b.st_dev and a.st_ino == b.st_ino
    except Exception:
        return False


def _harmless_device(target):
    return target.startswith(ALLOWED_DEV_PREFIXES)


def unexpected_hardware_access(baseline_fds, owned_root, stock_pids):
    """Flag new physical device access by stock or new processes.

    Baseline stock processes may keep their pre-existing device handles.
    Any new non-harmless /dev target for a baseline process, or any
    non-harmless device access by a process not present at baseline, is
    unsafe.  Flashing/MCU command-line tools are always refused.
    """
    bad = []
    for pid in pids():
        if not _same_root(pid):
            continue
        cmd = cmdline(pid)
        if FORBIDDEN_HARDWARE.search(cmd):
            bad.append({"pid": pid, "reason": "cmdline_hardware", "cmd": cmd[:300]})
            continue
        fds = device_fds(pid)
        if not fds:
            continue
        st = proc_stat(pid)
        base = baseline_fds.get(str(pid))
        same = bool(base and st and base.get("starttime") == st.get("starttime"))
        if same:
            new = [f for f in fds if f not in base.get("fds", []) and not _harmless_device(f)]
            if new:
                bad.append({"pid": pid, "reason": "new_device_fd", "fds": new[:6],
                            "cmd": cmd[:200]})
        else:
            physical = [f for f in fds if not _harmless_device(f)]
            if physical:
                bad.append({"pid": pid, "reason": "new_process_device_fd",
                            "fds": physical[:6], "cmd": cmd[:200]})
    return bad


class Monitor(object):
    def __init__(self, root, token, owned_root, update_script,
                 meminfo_path="/proc/meminfo", psi_path="/proc/pressure/memory",
                 thermal_root="/sys/class/thermal", hwmon_root="/sys/class/hwmon",
                 fw_printenv="/sbin/fw_printenv", state_dir="/tmp",
                 update_proc_root="/proc",
                 interval=5.0, max_samples=100000):
        self.root = root
        self.token = token
        self.owned_root = owned_root
        self.update_script = update_script
        self.meminfo_path = meminfo_path
        self.psi_path = psi_path
        self.thermal_root = thermal_root
        self.hwmon_root = hwmon_root
        self.fw_printenv = fw_printenv
        self.state_dir = state_dir
        self.update_proc_root = update_proc_root
        self.interval = interval
        self.max_samples = max_samples
        self.baseline = None
        self.samples = []
        self.failures = []
        self.abort_reason = None
        self._abort = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self.max_thermal_c = None
        self.min_mem_available_kb = None
        self.min_disk_free_kb = None
        self.max_root_growth_kb = 0
        self.peak_mem_used_kb = None
        self.max_schedule_delay_s = 0.0

    def baseline_snapshot(self):
        if not os.path.isfile(self.update_script):
            raise MonitorError("reviewed update-check script missing")
        validate = verify_update_state(self.update_script, self.fw_printenv,
                                       self.state_dir, self.update_proc_root)
        stock = stock_processes(self.owned_root)
        counts = {"moonraker": 0, "klipper": 0, "mcu": 0}
        for s in stock:
            counts[s["kind"]] += 1
        if counts["moonraker"] < 4 or counts["klipper"] < 1 or counts["mcu"] < 1:
            raise MonitorError("stock process baseline incomplete: %r" % counts)
        survivors = [p for p in stock if os.path.exists("/proc/%d" % p["pid"]) and
                     proc_stat(p["pid"]) and proc_stat(p["pid"])["starttime"] == p["starttime"]]
        if len(survivors) != len(stock):
            raise MonitorError("stock processes changed during baseline")
        listeners = tcp_entries()
        for port in STOCK_PORTS:
            if not any(e["port"] == port and e["state"] == "0A" for e in listeners):
                raise MonitorError("stock port %d is not listening" % port)
        uds = sorted(glob.glob(STOCK_UDS_GLOB))
        if not uds:
            raise MonitorError("no stock /tmp/klippy_uds* socket found")
        for path in uds:
            if not stat.S_ISSOCK(os.stat(path).st_mode):
                raise MonitorError("stock UDS is not a socket: %s" % path)
        http_state = public_stock_state()
        print_states = {}
        for port in STOCK_PORTS:
            active, detail = print_state(port, http_state)
            print_states[str(port)] = detail
            if active:
                raise MonitorError("printer on port %d is actively printing/paused" % port)
        temps, limits = thermal_readings(self.thermal_root, self.hwmon_root)
        if not temps:
            raise MonitorError("no readable thermal sensor; thermal monitoring unavailable")
        thermal_limit = min(limits.values()) if limits else DEFAULT_THERMAL_LIMIT_C
        if thermal_limit <= 0:
            thermal_limit = DEFAULT_THERMAL_LIMIT_C
        for name, val in temps.items():
            if val >= thermal_limit:
                raise MonitorError("thermal baseline %s %.1f C at/above limit %.1f C" %
                                   (name, val, thermal_limit))
        mem = meminfo(self.meminfo_path)
        avail = mem.get("MemAvailable")
        if avail is None or avail < MIN_MEM_KB:
            raise MonitorError("MemAvailable below baseline threshold: %r" % avail)
        d = None
        try:
            st = os.statvfs("/mnt/UDISK")
            d = st.f_bavail * st.f_frsize // 1024
        except Exception as e:
            raise MonitorError("cannot stat UDISK: %r" % e)
        if d < MIN_DISK_KB:
            raise MonitorError("UDISK free below threshold: %d kB" % d)
        baseline = {
            "schema": "sonicpad-phase2d-monitor-baseline/1",
            "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "baseline_all_pids": sorted(pids()),
            "device_fds": hardware_snapshot(),
            "stock_processes": stock,
            "stock_uds": uds,
            "stock_http": http_state,
            "print_states": print_states,
            "thermal_limit_c": thermal_limit,
            "thermal_limit_source": "lowest readable trip point" if limits else "documented default 80 C",
            "thermal_trip_points": limits,
            "thermal_readings": temps,
            "mem_available_kb": avail,
            "mem_total_kb": mem.get("MemTotal"),
            "udisk_free_kb": d,
            "root_bytes_baseline": dir_size(self.root),
            "update_check": validate,
        }
        self.baseline = baseline
        self.min_mem_available_kb = avail
        self.min_disk_free_kb = d
        self.max_thermal_c = max(temps.values())
        return baseline

    def _sample(self):
        failures = []
        mem = meminfo(self.meminfo_path)
        avail = mem.get("MemAvailable")
        if avail is None:
            failures.append("MemAvailable missing")
        else:
            self.min_mem_available_kb = avail if self.min_mem_available_kb is None else min(self.min_mem_available_kb, avail)
            total = mem.get("MemTotal")
            if total:
                used = total - avail
                self.peak_mem_used_kb = used if self.peak_mem_used_kb is None else max(self.peak_mem_used_kb, used)
            if avail < MIN_MEM_KB:
                failures.append("MemAvailable %d kB below %d kB" % (avail, MIN_MEM_KB))
        psi = psi_memory(self.psi_path)
        if psi is not None:
            some = psi.get("some", {}).get("avg10", 0.0)
            full = psi.get("full", {}).get("avg10", 0.0)
            if some >= MIN_PSI_SOME or full >= MIN_PSI_FULL:
                failures.append("memory PSI high: some=%s full=%s" % (some, full))
        try:
            st = os.statvfs("/mnt/UDISK")
            free = st.f_bavail * st.f_frsize // 1024
            self.min_disk_free_kb = free if self.min_disk_free_kb is None else min(self.min_disk_free_kb, free)
            if free < MIN_DISK_KB:
                failures.append("UDISK free %d kB below %d kB" % (free, MIN_DISK_KB))
        except Exception as e:
            failures.append("cannot stat UDISK: %r" % e)
        try:
            growth_kb = (dir_size(self.root) - self.baseline["root_bytes_baseline"]) // 1024
            self.max_root_growth_kb = max(self.max_root_growth_kb, growth_kb)
            if growth_kb > MAX_ROOT_GROWTH_KB:
                failures.append("owned root grew %d kB beyond %d kB" % (growth_kb, MAX_ROOT_GROWTH_KB))
        except Exception as e:
            failures.append("cannot measure owned root: %r" % e)
        temps, _ = thermal_readings(self.thermal_root, self.hwmon_root)
        if not temps:
            failures.append("thermal monitoring lost")
        else:
            self.max_thermal_c = max(temps.values()) if self.max_thermal_c is None else max(self.max_thermal_c, max(temps.values()))
            limit = self.baseline["thermal_limit_c"]
            for name, val in temps.items():
                if val >= limit:
                    failures.append("thermal %s %.1f C at/above limit %.1f C" % (name, val, limit))
        stock = stock_processes(self.owned_root)
        if stock != self.baseline["stock_processes"]:
            failures.append("stock process set/identity changed")
        listeners = tcp_entries()
        for port in STOCK_PORTS:
            if not any(e["port"] == port and e["state"] == "0A" for e in listeners):
                failures.append("stock port %d stopped listening" % port)
        for path in self.baseline["stock_uds"]:
            try:
                if not stat.S_ISSOCK(os.stat(path).st_mode):
                    failures.append("stock UDS is not a socket: %s" % path)
            except OSError:
                failures.append("stock UDS disappeared: %s" % path)
        try:
            http_state = public_stock_state()
            if http_state != self.baseline["stock_http"]:
                failures.append("stock HTTP state changed")
            for port in STOCK_PORTS:
                active, detail = print_state(port, http_state)
                if active:
                    failures.append("printer on port %d became printing/paused" % port)
        except Exception as e:
            failures.append("stock HTTP health failed: %r" % e)
        try:
            verify_update_state(self.update_script, self.fw_printenv,
                                self.state_dir, self.update_proc_root)
        except Exception as e:
            failures.append("update-state safety check failed: %r" % e)
        stock_pids = {p["pid"] for p in self.baseline["stock_processes"]}
        bad = unexpected_hardware_access(self.baseline.get("device_fds", {}),
                                         self.owned_root, stock_pids)
        if bad:
            failures.append("unexpected physical hardware access: %r" % bad[:3])
        return failures

    def run_loop(self, abort_callback=None):
        try:
            self.baseline = self.baseline or self.baseline_snapshot()
            next_t = time.monotonic()
            while not self._stop.is_set():
                pre = time.monotonic()
                failures = self._sample()
                after = time.monotonic()
                delay = max(0.0, after - next_t)
                self.max_schedule_delay_s = max(self.max_schedule_delay_s, delay)
                if delay > MAX_SCHEDULE_DELAY_S:
                    failures.append("monitor scheduling delay %.1f s exceeds %.1f s" %
                                    (delay, MAX_SCHEDULE_DELAY_S))
                self.samples.append({"monotonic": after,
                                     "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                     "loop_seconds": round(after - pre, 3),
                                     "stock_processes": len(stock_processes(self.owned_root))})
                if len(self.samples) >= self.max_samples:
                    failures.append("monitor sample limit reached")
                if failures:
                    self.abort_reason = "; ".join(failures)
                    self.failures = failures
                    self._abort.set()
                    if abort_callback:
                        abort_callback(self.abort_reason)
                    return
                next_t += self.interval
                remaining = next_t - time.monotonic()
                if remaining > 0:
                    self._stop.wait(remaining)
                else:
                    # missed deadline; next iteration's delay check records it
                    self._stop.wait(0)
        except Exception as e:
            self.abort_reason = "monitor exception: %r" % (e,)
            self.failures = [self.abort_reason]
            self._abort.set()
            if abort_callback:
                abort_callback(self.abort_reason)

    def start(self, abort_callback=None):
        self._thread = threading.Thread(target=self.run_loop, args=(abort_callback,), daemon=True)
        self._thread.start()
        return self._thread

    def stop(self):
        self._stop.set()

    def summary(self):
        return {
            "schema": "sonicpad-phase2d-monitor-summary/1",
            "baseline": self.baseline,
            "sample_count": len(self.samples),
            "failures": self.failures,
            "abort_reason": self.abort_reason,
            "min_mem_available_kb": self.min_mem_available_kb,
            "peak_mem_used_kb": self.peak_mem_used_kb,
            "min_udisk_free_kb": self.min_disk_free_kb,
            "max_root_growth_kb": self.max_root_growth_kb,
            "max_thermal_c": self.max_thermal_c,
            "max_schedule_delay_s": round(self.max_schedule_delay_s, 3),
        }
