#!/usr/bin/env python3
"""Device-side Phase 2C native ARM64 builder experiment runner.

Runs only on the real SonicPad after explicit approval. It uses the installed
builder package and private Python 3.12 runtime, creates an owned temporary
workspace on /mnt/UDISK, builds and validates an STM32F401 Ender-3 S1 Plus
firmware locally, exports it to an owned test directory, measures resources and
records stock-service continuity. It never flashes an MCU, sends printer
commands, restarts services or contacts the network.
"""
import argparse
import glob
import hashlib
import json
import os
import resource
import shutil
import sys
import threading
import time
from pathlib import Path

MAGIC = "SONICPAD_PHASE2C_NATIVE_BUILDER_OWNER"
DEFAULT_PACKAGE = "/opt/sonicpad-mcu-builder"
PINNED_SHA = "ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def meminfo():
    d = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":", 1)
            d[k] = int(v.strip().split()[0]) * 1024
    return d


def loadavg():
    with open("/proc/loadavg") as f:
        return [float(x) for x in f.read().split()[:3]]


def thermal_c():
    out = []
    for p in glob.glob("/sys/class/thermal/thermal_zone*/temp") + \
             glob.glob("/sys/class/hwmon/hwmon*/temp*_input"):
        try:
            v = int(open(p).read().strip())
            out.append(v / 1000.0 if v > 1000 else v)
        except Exception:
            pass
    return max(out) if out else None


def disk_usage(path):
    u = shutil.disk_usage(path)
    return {"total": u.total, "used": u.used, "free": u.free}


def cpu_stat():
    with open("/proc/stat") as f:
        vals = [int(x) for x in f.readline().split()[1:]]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return sum(vals), idle


def proc_cmdline(pid):
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace")
    except Exception:
        return ""


def stock_snapshot(owned_root):
    services = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        cmd = proc_cmdline(pid)
        if owned_root in cmd:
            continue
        kind = None
        if "moonraker.py" in cmd:
            kind = "moonraker"
        elif "klipper_mcu" in cmd:
            kind = "mcu"
        elif "klippy.py" in cmd:
            kind = "klipper"
        if kind:
            services.append({"kind": kind, "pid": pid})
    counts = {"moonraker": 0, "klipper": 0, "mcu": 0}
    for s in services:
        counts[s["kind"]] += 1
    # Listening TCP ports from /proc/net/tcp{,6}.
    ports = set()
    for p in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            for line in open(p).read().splitlines()[1:]:
                parts = line.split()
                if parts[3] == "0A":
                    ports.add(int(parts[1].split(":")[1], 16))
        except Exception:
            pass
    expected_ports = [7125, 7126, 7127, 7128]
    missing = [p for p in expected_ports if p not in ports]
    uds = sorted(glob.glob("/tmp/klippy_uds*"))
    return {"counts": counts, "missing_ports": missing, "uds": uds,
            "ok": counts["moonraker"] >= 4 and counts["klipper"] >= 1 and counts["mcu"] >= 1
                  and not missing and bool(uds)}


class Sampler(threading.Thread):
    def __init__(self, root, interval=2.0):
        super().__init__(daemon=True)
        self.root = root
        self.interval = interval
        self.stop = threading.Event()
        self.samples = []

    def run(self):
        while not self.stop.is_set():
            try:
                m = meminfo()
                d = disk_usage(self.root)
                cpu, idle = cpu_stat()
                self.samples.append({
                    "t": time.time(), "mem_available": m.get("MemAvailable", 0),
                    "mem_total": m.get("MemTotal", 0), "disk_free": d["free"],
                    "load": loadavg(), "thermal_c": thermal_c(),
                    "cpu_total": cpu, "cpu_idle": idle,
                })
            except Exception as ex:
                self.samples.append({"t": time.time(), "error": type(ex).__name__ + ": " + str(ex)})
            self.stop.wait(self.interval)


def cleanup_owned(root):
    root = os.path.realpath(root)
    base = os.path.realpath("/mnt/UDISK")
    if not (root == base or root.startswith(base + os.sep)):
        raise SystemExit("refusing cleanup outside /mnt/UDISK")
    marker = os.path.join(root, "OWNER.json")
    if not os.path.isfile(marker):
        raise SystemExit("refusing cleanup: ownership marker missing")
    with open(marker) as f:
        m = json.load(f)
    if m.get("magic") != MAGIC:
        raise SystemExit("refusing cleanup: ownership magic mismatch")
    if os.path.realpath(os.path.dirname(root)).startswith("/mnt/UDISK"):
        print("cleanup removes only owned root:", root)
    shutil.rmtree(root)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--token", required=True)
    ap.add_argument("--root", default=None)
    ap.add_argument("--builder-package", default=DEFAULT_PACKAGE)
    ap.add_argument("--config", default=None)
    ap.add_argument("--source", default=None)
    ap.add_argument("--result-file", default=None)
    ap.add_argument("--rehearsal", action="store_true")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--jobs", type=int, default=2)
    args = ap.parse_args(argv)
    pkg = os.path.abspath(args.builder_package)
    config_path = args.config or os.path.join(pkg, "configs", "stm32f401-64k-usart1.config")
    source_path = args.source or os.path.join(
        pkg, "mcu_builder", "sources", "klipper-v0.14.0.tar.gz")
    if not args.token.replace("-", "").replace("_", "").isalnum():
        raise SystemExit("token must be alphanumeric")
    root = args.root or ("/mnt/UDISK/c6-native-builder-" + args.token)
    if not root.startswith("/mnt/UDISK/") or os.path.islink("/mnt/UDISK") or os.path.islink(root):
        raise SystemExit("refusing root outside a real /mnt/UDISK")
    if os.path.exists(root):
        raise SystemExit("owned root already exists; refusing pre-existing data")
    os.makedirs(root, mode=0o700)
    marker = {"magic": MAGIC, "token": args.token, "pid": os.getpid(),
              "started": time.time(), "root": root}
    with open(os.path.join(root, "OWNER.json"), "w") as f:
        json.dump(marker, f)
    result = {"schema": "sonicpad-phase2c-native-builder/1", "token": args.token,
              "started": time.time(), "rehearsal": bool(args.rehearsal), "root": root,
              "physical_flash": False, "printer_commands": False}
    try:
        if args.rehearsal:
            result["stock_before"] = {"rehearsal": "not_applicable"}
            stock_ok = True
        else:
            result["stock_before"] = stock_snapshot(root)
            if not result["stock_before"]["ok"]:
                raise SystemExit("stock services are not healthy before the experiment; aborting")
            stock_ok = True
        if sha256(source_path) != PINNED_SHA:
            raise SystemExit("pinned Klipper source SHA-256 mismatch")
        result["source_sha256"] = PINNED_SHA
        # Ensure builder Python is the private runtime and builder imports cleanly.
        sys.path.insert(0, pkg)
        from mcu_builder.core import Builder, sha256_file
        cfg = open(config_path).read()
        result["config_sha256"] = hashlib.sha256(cfg.encode()).hexdigest()
        b = Builder({
            "source_archive": source_path,
            "workspace_root": os.path.join(root, "workspaces"),
            "output_root": os.path.join(root, "klipper_out"),
            "logs_root": os.path.join(root, "logs"),
            "export_root": os.path.join(root, "export"),
            "toolchain_paths": [os.path.join(pkg, "bin")],
            "jobs": args.jobs, "timeout_seconds": 1800,
            "min_free_bytes": 64 * 1024 * 1024,
            "version": "v0.14.0+c9559fa",
        })
        sampler = Sampler(root)
        ru0 = resource.getrusage(resource.RUSAGE_CHILDREN)
        t0 = time.time()
        sampler.start()
        try:
            r = b.build(cfg, build_id="native-" + args.token)
        finally:
            sampler.stop.set()
            sampler.join(timeout=5)
        ru1 = resource.getrusage(resource.RUSAGE_CHILDREN)
        elapsed = time.time() - t0
        m = r["manifest"]
        result["build"] = {
            "build_id": r["build_id"], "status": r["status"], "seconds": round(elapsed, 1),
            "outputs": m["outputs"], "validation": m["validation"],
            "toolchain": m["toolchain"], "source": m["source"],
            "flash_eligibility": m["flash_eligibility"],
        }
        valid = [s for s in sampler.samples if "error" not in s]
        result["metrics"] = {
            "wall_seconds": round(elapsed, 1),
            "children_user_seconds": round(ru1.ru_utime - ru0.ru_utime, 2),
            "children_sys_seconds": round(ru1.ru_stime - ru0.ru_stime, 2),
            "max_rss_children_kib": ru1.ru_maxrss,
            "peak_mem_used_bytes": max((s["mem_total"] - s["mem_available"] for s in valid), default=None),
            "min_mem_available_bytes": min((s["mem_available"] for s in valid), default=None),
            "max_thermal_c": max((s["thermal_c"] for s in valid if s["thermal_c"] is not None), default=None),
            "min_disk_free_bytes": min((s["disk_free"] for s in valid), default=None),
            "max_load_1m": max((s["load"][0] for s in valid), default=None),
            "cpu_busy_fraction": None,
            "samples": len(sampler.samples),
            "sample_errors": [s["error"] for s in sampler.samples if "error" in s][:5],
        }
        # Calculate CPU busy fraction from /proc/stat samples.
        if len(valid) >= 2:
            a, z = valid[0], valid[-1]
            dt = z["cpu_total"] - a["cpu_total"]
            di = z["cpu_idle"] - a["cpu_idle"]
            if dt > 0:
                result["metrics"]["cpu_busy_fraction"] = round((dt - di) / dt, 4)
        # Validate and export to an owned test directory, never the real USB.
        primary = os.path.join(r["output_dir"], "klipper.bin")
        if sha256_file(primary) != m["outputs"]["klipper.bin"]["sha256"]:
            raise SystemExit("validated output hash mismatch")
        export_dir = os.path.join(root, "export")
        os.makedirs(export_dir, exist_ok=True)
        dest = os.path.join(export_dir, "klipper.bin")
        shutil.copyfile(primary, dest)
        if sha256(dest) != m["outputs"]["klipper.bin"]["sha256"]:
            raise SystemExit("exported copy hash mismatch")
        result["export"] = {"path": dest, "bytes": os.path.getsize(dest),
                            "sha256": sha256(dest), "matches_manifest": True,
                            "simulated_test_directory": True}
        if not args.rehearsal:
            result["stock_after"] = stock_snapshot(root)
            if not result["stock_after"]["ok"]:
                raise SystemExit("stock services became unhealthy after the experiment")
        else:
            result["stock_after"] = {"rehearsal": "not_applicable"}
        result["ok"] = True
        result["finished"] = time.time()
    except Exception as e:
        result["ok"] = False
        result["error"] = type(e).__name__ + ": " + str(e)
        result["finished"] = time.time()
        print("NATIVE_BUILDER_FAIL", json.dumps(result, indent=2), flush=True)
        if args.result_file:
            with open(args.result_file, "w") as f:
                json.dump(result, f, indent=2)
        if not args.keep:
            try:
                cleanup_owned(root)
            except Exception as ce:
                print("cleanup error:", ce, file=sys.stderr)
        return 1
    print("NATIVE_BUILDER_RESULT", json.dumps(result, indent=2), flush=True)
    print("NATIVE_BUILDER_OK", flush=True)
    if args.result_file:
        with open(args.result_file, "w") as f:
            json.dump(result, f, indent=2)
    if not args.keep:
        cleanup_owned(root)
        print("NATIVE_BUILDER_CLEANED", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
