#!/usr/bin/env python3
"""Independent workstation-side monitor for the Phase 0C-5 physical test.

Polls a read-only probe on the device over SSH. Saves JSONL samples, periodic
test log snapshots, and a summary. It does not write to the device.
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import time


def parse_json_output(text):
    text = text.strip()
    if not text:
        raise ValueError("empty probe output")
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON in probe output")
    return json.loads(text[start:end + 1])


def run_probe(plink, host, hostkey, password, probe_bytes, extra_args, timeout):
    remote = "/usr/bin/python3.7 -"
    if extra_args:
        remote += " " + " ".join(extra_args)
    p = subprocess.run(
        [plink, "-ssh", "-batch", "-hostkey", hostkey, "-pw", password,
         "root@%s" % host, remote],
        input=probe_bytes, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=timeout)
    return parse_json_output(p.stdout.decode("utf-8", "replace"))


def public_state(sample):
    out = {}
    for port, obj in sample.get("stock", {}).get("http", {}).items():
        res = (obj.get("json") or {}).get("result", {}) if isinstance(obj, dict) else {}
        out[port] = {"http": obj.get("http") if isinstance(obj, dict) else None,
                     "klippy_connected": res.get("klippy_connected"),
                     "klippy_state": res.get("klippy_state")}
    return out


def stock_pids(sample):
    return sorted([(p.get("kind"), p.get("pid"), p.get("starttime"))
                   for p in sample.get("stock", {}).get("processes", [])])


def update_active(sample):
    upd = sample.get("update", {})
    active = []
    for p in upd.get("processes", []):
        cmd = p.get("cmdline", "")
        if "/sbin/swupdate-progress -w" in cmd and "swupdate-progress" in cmd:
            continue
        active.append(p)
    fw = upd.get("fw_env", {})
    for k in ("swu_mode", "swu_software", "swu_param", "swu_next"):
        if fw.get(k):
            active.append({"fw_env": k, "value": fw.get(k)})
    for path, present in (upd.get("markers") or {}).items():
        if present:
            active.append({"marker": path})
    if not upd.get("fw_read_ok", True):
        active.append({"fw_env_unreadable": fw.get("error")})
    return active


def test_ready(sample):
    t = sample.get("test", {})
    srv = (((t.get("http_server") or {}).get("json") or {}).get("result") or {})
    pri = (((t.get("http_printer") or {}).get("json") or {}).get("result") or {})
    return bool(srv.get("klippy_connected") and srv.get("klippy_state") == "ready"
                and pri.get("state") == "ready")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plink", default=r"C:\Program Files\PuTTY\plink.exe")
    ap.add_argument("--host", required=True)
    ap.add_argument("--hostkey", required=True)
    ap.add_argument("--password-env", default="C3_DEVICE_PASSWORD")
    ap.add_argument("--probe", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--duration", type=int, default=720)
    ap.add_argument("--interval", type=float, default=10.0)
    ap.add_argument("--logs-every", type=int, default=3)
    ap.add_argument("--baseline")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--logs", action="store_true")
    args = ap.parse_args()
    password = os.environ.get(args.password_env)
    if not password:
        print("missing password environment variable %s" % args.password_env, file=sys.stderr)
        return 2
    with open(args.probe, "rb") as f:
        probe_bytes = f.read()
    os.makedirs(args.out_dir, exist_ok=True)
    baseline = None
    if args.baseline:
        with open(args.baseline) as f:
            baseline = json.load(f)
    baseline_stock = stock_pids(baseline) if baseline else None
    baseline_http = public_state(baseline) if baseline else None
    samples_path = os.path.join(args.out_dir, "samples.jsonl")
    logs_dir = os.path.join(args.out_dir, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    probe_error_count = 0
    active_update_events = []
    ws_ok = ws_fail = 0
    monitor = {
        "started_epoch": time.time(),
        "duration": args.duration,
        "interval": args.interval,
        "sample_count": 0,
        "probe_error_count": 0,
        "samples_with_test_ready": 0,
        "ws_ok": 0,
        "ws_fail": 0,
        "listener_isolation_failures": 0,
        "stock_pid_changes": 0,
        "stock_http_state_changes": 0,
        "active_update_events": [],
        "min_mem_available_kb": None,
        "min_udisk_free_kb": None,
        "max_test_rss_kb": {"klipper": 0, "moonraker": 0, "monitor": 0},
        "clock_samples": [],
    }
    if args.once:
        sample = run_probe(args.plink, args.host, args.hostkey, password,
                           probe_bytes, ["--logs"] if args.logs else [], 40)
        with open(os.path.join(args.out_dir, "once.json"), "w") as f:
            json.dump(sample, f, indent=2)
        print("once probe ok: time=%s stock_pids=%s test_root=%s" % (
            sample.get("time"), len(sample.get("stock", {}).get("processes", [])),
            sample.get("test", {}).get("root_exists")))
        return 0

    end = time.time() + args.duration
    index = 0
    while time.time() < end:
        t0 = time.time()
        extra = ["--logs"] if (args.logs_every and index % args.logs_every == 0) else []
        try:
            sample = run_probe(args.plink, args.host, args.hostkey, password,
                               probe_bytes, extra, 40)
        except Exception as e:
            probe_error_count += 1
            sample = {"time": time.time(), "probe_error": repr(e)}
            print("probe error %d: %r" % (index, e), flush=True)
        logs = sample.pop("logs", None)
        if logs:
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(sample.get("time", time.time())))
            for rel, text in logs.items():
                dest = os.path.join(logs_dir, stamp + "__" + rel.replace("/", "_"))
                with open(dest, "w", encoding="utf-8") as f:
                    f.write(text)
        if "probe_error" not in sample:
            monitor["sample_count"] += 1
            mem = (sample.get("memory") or {}).get("MemAvailable")
            disk = (sample.get("disk") or {}).get("free_kb")
            if mem is not None:
                monitor["min_mem_available_kb"] = mem if monitor["min_mem_available_kb"] is None else min(monitor["min_mem_available_kb"], mem)
            if disk is not None:
                monitor["min_udisk_free_kb"] = disk if monitor["min_udisk_free_kb"] is None else min(monitor["min_udisk_free_kb"], disk)
            if test_ready(sample):
                monitor["samples_with_test_ready"] += 1
            t = sample.get("test", {})
            ws = t.get("ws") or {}
            if ws.get("ok"):
                monitor["ws_ok"] += 1
            elif t.get("root_exists"):
                monitor["ws_fail"] += 1
            lis = t.get("listener") or {}
            if t.get("root_exists") and not (lis.get("loopback_ok") and lis.get("owned_ok")):
                monitor["listener_isolation_failures"] += 1
            if baseline_stock is not None and stock_pids(sample) != baseline_stock:
                monitor["stock_pid_changes"] += 1
            if baseline_http is not None and public_state(sample) != baseline_http:
                monitor["stock_http_state_changes"] += 1
            active = update_active(sample)
            if active:
                monitor["active_update_events"].append({"time": sample.get("time"), "active": active})
            for name, info in (t.get("processes") or {}).items():
                if info and info.get("rss_kb") is not None:
                    monitor["max_test_rss_kb"][name] = max(monitor["max_test_rss_kb"].get(name, 0), info["rss_kb"])
            clock = t.get("clock")
            if clock and clock.get("available"):
                if len(monitor["clock_samples"]) < 3:
                    monitor["clock_samples"].append({"time": sample.get("time"), "clock": clock})
        with open(samples_path, "a") as f:
            f.write(json.dumps(sample, sort_keys=True) + "\n")
        if index % 6 == 0:
            print("sample=%d test_root=%s ready=%s mem=%s disk=%s ws=%s" % (
                index, (sample.get("test") or {}).get("root_exists"),
                test_ready(sample),
                (sample.get("memory") or {}).get("MemAvailable"),
                (sample.get("disk") or {}).get("free_kb"),
                ((sample.get("test") or {}).get("ws") or {}).get("ok")), flush=True)
        index += 1
        sleep_for = args.interval - (time.time() - t0)
        if sleep_for > 0:
            time.sleep(sleep_for)
    monitor["finished_epoch"] = time.time()
    monitor["probe_error_count"] = probe_error_count
    monitor["ws_ok"] = monitor["ws_ok"]
    monitor["ws_fail"] = monitor["ws_fail"]
    with open(os.path.join(args.out_dir, "summary.json"), "w") as f:
        json.dump(monitor, f, indent=2)
    print("monitor summary written; samples=%d errors=%d ws_ok=%d ws_fail=%d" % (
        monitor["sample_count"], probe_error_count, monitor["ws_ok"], monitor["ws_fail"]), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
