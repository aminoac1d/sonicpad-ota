#!/usr/bin/env python3
"""Read-only 15-minute stability monitor for the activated RC8 runtime.

Connects over SSH (PuTTY plink on the reviewer host), performs passive local
HTTP/status probes on the device, and writes JSONL samples plus a summary.
It never starts/stops services, changes configuration, or sends printer
G-code/heating/movement commands.
"""
import argparse
import json
import time
from pathlib import Path
import subprocess
import sys


REMOTE_CODE = r'''
import json, os, sqlite3, struct, subprocess, time, urllib.request
from pathlib import Path

root = Path("/mnt/UDISK/sonicpad")
out = {"device_epoch": int(time.time())}
try:
    out["uptime_s"] = float(open("/proc/uptime").read().split()[0])
except Exception:
    out["uptime_s"] = None
try:
    cmdline = Path("/proc/cmdline").read_text("utf-8").strip().split()
    out["kernel_root"] = next((x[5:] for x in cmdline if x.startswith("root=")), None)
except Exception:
    out["kernel_root"] = None
try:
    out["release_marker"] = Path("/etc/sonicpad-release").read_text("utf-8").strip()
except Exception:
    out["release_marker"] = None
def link(name):
    p = root / name
    try:
        return os.readlink(str(p)) if p.is_symlink() else None
    except OSError:
        return None
out["current"] = link("current")
out["previous"] = link("previous")
try:
    out["runtime_ready"] = Path(root / "state/runtime-ready").read_text("utf-8").strip()
except Exception:
    out["runtime_ready"] = None
markers = {}
for name in (".phase3-trial", ".phase3-pending", ".phase3-restart-pending",
             ".phase3-activation-rejected"):
    markers[name] = os.path.exists(str(root / name))
out["markers"] = markers
def read_json(path):
    try:
        return json.loads(Path(path).read_text("utf-8"))
    except Exception:
        return None
h = read_json(root / "state/health.json") or {}
d = h.get("details") or {}
out["health"] = {
    "current": h.get("current"), "healthy": h.get("healthy"),
    "failure_streak": h.get("failure_streak"),
    "sample_count": h.get("sample_count"),
    "last_sample_utc": h.get("last_sample_utc"),
    "trial": h.get("trial"), "trial_result": h.get("trial_result"),
    "restart_pending": h.get("restart_pending"),
    "restart_retry_result": h.get("restart_retry_result"),
    "infrastructure_ok": h.get("infrastructure_ok"),
    "expected_offline_slots": d.get("expected_offline_slots"),
    "unexpected_klipper_errors": d.get("unexpected_klipper_errors"),
    "errors": d.get("errors") or [],
    "compat": d.get("klipper_compat") or {},
    "freshness": d.get("freshness") or {},
}
c = read_json(root / "state/klipper-compat-slot2.json") or {}
out["compat_slot2"] = {
    "present": bool(c), "ok": c.get("ok"), "schema": c.get("schema"),
    "slot": c.get("slot"), "pid": c.get("pid"),
    "patches": c.get("patches"), "commands": c.get("commands"),
    "errors": c.get("errors"), "updated_utc": c.get("updated_utc"),
}
led = read_json(root / "state/overlay-migration.json") or {}
out["overlay"] = {
    "ledger_status": led.get("status"), "changed": led.get("changed"),
    "manifest_sha256": led.get("manifest_sha256"),
    "trusted_lower": (led.get("source") or {}).get("trusted_lower"),
}
def sha(path):
    import hashlib
    try:
        h = hashlib.sha256()
        with open(str(path), "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        return h.hexdigest()
    except Exception:
        return None
out["manifest_merged_sha256"] = sha(Path("/usr/lib/sonicpad/overlay-managed/current/manifest.json"))
out["manifest_upper_sha256"] = sha(Path("/overlay/upper/usr/lib/sonicpad/overlay-managed/current/manifest.json"))
out["helper_hashes"] = {
    "phase3k_multiprinter.py": sha(root / "usr/lib/sonicpad/phase3k_multiprinter.py"),
    "sitecustomize.py": sha(root / "usr/lib/sonicpad/moonraker_compat/sitecustomize.py"),
}
counts = {"klipper": 0, "moonraker": 0, "builder": 0, "proxy": 0, "health": 0, "nginx": 0}
for pid in os.listdir("/proc"):
    if not pid.isdigit():
        continue
    try:
        args = Path("/proc/%s/cmdline" % pid).read_bytes().split(b"\0")
    except OSError:
        continue
    if not args or not any(args):
        continue
    if any(b"klippy.py" in a for a in args) and any(b"/tmp/klippy_uds2" in a for a in args):
        counts["klipper"] += 1
    if any(b"moonraker.py" in a for a in args):
        counts["moonraker"] += 1
    if any(b"mcu_builder.service" in a for a in args):
        counts["builder"] += 1
    if any(b"mcu_builder.routing_proxy" in a for a in args):
        counts["proxy"] += 1
    if any(b"health_supervisor.py" in a for a in args):
        counts["health"] += 1
    if any(b"nginx" in a for a in args):
        counts["nginx"] += 1
out["proc_counts"] = counts
out["serial"] = {
    "by_id_exists": os.path.exists("/dev/serial/by-id/usb_serial_2"),
    "tty": os.path.basename(os.path.realpath("/dev/serial/by-id/usb_serial_2"))
    if os.path.exists("/dev/serial/by-id/usb_serial_2") else None,
}
def get_json(url, timeout=3):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except Exception as exc:
        return None, {"error": "%s: %s" % (type(exc).__name__, exc)}
def get_status(url, timeout=3):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status
    except Exception:
        return None
ports = {}
for port in (7125, 7126, 7127, 7128):
    status, doc = get_json("http://127.0.0.1:%d/server/info" % port)
    result = doc.get("result") if isinstance(doc, dict) else None
    ports[str(port)] = {
        "status": status, "klippy_connected": (result or {}).get("klippy_connected"),
        "klippy_state": (result or {}).get("klippy_state"),
    }
out["moonraker_ports"] = ports
status, info = get_json("http://127.0.0.1:7126/printer/info")
out["slot2_printer"] = {
    "status": status, "state": (info.get("result") or {}).get("state"),
    "software_version": (info.get("result") or {}).get("software_version"),
}
status, stats = get_json(
    "http://127.0.0.1:7126/printer/objects/query?print_stats&heater_bed&extruder")
obj = ((stats.get("result") or {}).get("status") or {}) if isinstance(stats, dict) else {}
ps = obj.get("print_stats") or {}
bed = obj.get("heater_bed") or {}
ext = obj.get("extruder") or {}
out["printer"] = {
    "query_status": status,
    "print_state": ps.get("state"),
    "heater_bed_target": bed.get("target"),
    "extruder_target": ext.get("target"),
    "heater_bed_temp": bed.get("temperature"),
    "extruder_temp": ext.get("temperature"),
}
hist = {}
for slot in (1, 2, 3, 4):
    try:
        con = sqlite3.connect(
            "file:/mnt/UDISK/.sonicpad_moonraker/slot%d/database/moonraker-sql.db?mode=ro&immutable=1" % slot,
            uri=True, timeout=2)
        hist[str(slot)] = con.execute("select count(*) from job_history").fetchone()[0]
        con.close()
    except Exception as exc:
        hist[str(slot)] = "ERR:%s" % type(exc).__name__
out["history_db_rows"] = hist
hstatus, hdoc = get_json("http://127.0.0.1:7125/server/history/list?limit=5")
out["history_api"] = {
    "status": hstatus,
    "count": ((hdoc.get("result") or {}).get("count")
              if isinstance(hdoc, dict) else None),
    "jobs_len": len(((hdoc.get("result") or {}).get("jobs") or [])
                    if isinstance(hdoc, dict) else []),
}
out["ui"] = {
    "root_status": get_status("http://127.0.0.1/"),
    "multi_machine_status": get_status("http://127.0.0.1/machine/multi_machine"),
    "backend_machine_status": get_status("http://127.0.0.1:8004/settings/machine_info/?method=get_machine_info"),
    "backend_multi_status": get_status("http://127.0.0.1:8004/settings/multimachine/?method=get_multi_printer_info"),
}
status, proxy = get_json("http://127.0.0.1:8005/__sonicpad_health")
out["proxy"] = {"status": status, "service": proxy.get("service"),
                "health": proxy.get("status"),
                "ota_isolation": proxy.get("ota_isolation"),
                "bootguide_guard": proxy.get("bootguide_guard")}
status, builder = get_json("http://127.0.0.1:8070/health")
out["builder"] = {"status": status, "service": builder.get("service"),
                  "health": builder.get("status"),
                  "source_commit": builder.get("source_commit")}
try:
    p = subprocess.run(["/usr/bin/python3.7", "-B", "/usr/lib/sonicpad/service_control.py",
                        "--root", "/mnt/UDISK/sonicpad", "verify"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    v = json.loads(p.stdout.decode("utf-8", "replace"))
    out["service_verify"] = {
        "ok": v.get("ok"), "errors": v.get("errors"),
        "builder": v.get("builder"), "proxy": v.get("proxy"),
        "slots": [{k: s.get(k) for k in ("slot", "configured", "state", "ready",
                                         "reason", "klipper_processes", "uds_exists")}
                  for s in v.get("slots", [])],
    }
except Exception as exc:
    out["service_verify"] = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
try:
    vfs = os.statvfs("/mnt/UDISK")
    out["udisk_free_bytes"] = vfs.f_bavail * vfs.f_frsize
    vfs = os.statvfs("/")
    out["overlay_free_bytes"] = vfs.f_bavail * vfs.f_frsize
except Exception:
    out["udisk_free_bytes"] = None
    out["overlay_free_bytes"] = None
slots = {}
for part in ("mmcblk0p7", "mmcblk0p8"):
    try:
        with open("/dev/" + part, "rb") as f:
            b = f.read(96)
        vals = struct.unpack_from("<5I6H2Q", b, 0)
        slots[part] = {"magic": b[:4].decode("latin1"), "inode_count": vals[1],
                       "mkfs_time": vals[2], "bytes_used": vals[12]}
    except Exception:
        slots[part] = None
out["slot_superblocks"] = slots
try:
    log = Path("/mnt/UDISK/printer_logs2/klippy.log").read_text("utf-8", "replace")
    out["klippy_log"] = {
        "loaded_mcu": log.count("Loaded MCU"),
        "printer_ready": log.count("Printer is ready"),
        "lost_communication": log.count("Lost communication with MCU"),
        "shutdown": log.count("Printer is shutdown"),
    }
except Exception:
    out["klippy_log"] = None
print(json.dumps(out, sort_keys=True))
'''


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", default="root@192.168.178.70")
    ap.add_argument("--plink", default=r"C:\Program Files\PuTTY\plink.exe")
    ap.add_argument("--hostkey",
                    default="SHA256:/sNjonSqG6t+rS1zJJYCttlKBzqZ/VOyKhxey2w6fn4")
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--duration", type=float, default=900.0)
    ap.add_argument("--interval", type=float, default=30.0)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args(argv)
    password = Path(args.password_file).read_text(encoding="utf-8").strip()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    samples_path = out_dir / "stability-samples.jsonl"
    summary_path = out_dir / "stability-summary.json"
    started = time.time()
    planned = max(0.0, args.duration)
    samples = []
    nominal_start = time.monotonic()
    targets = []
    offset = 0.0
    while offset <= planned + 1e-6:
        targets.append(offset)
        offset += args.interval
    if not targets or targets[-1] < planned - 1e-6:
        targets.append(planned)
    with open(str(samples_path), "w", encoding="utf-8", newline="\n") as samples_file:
        for index, target_elapsed in enumerate(targets):
            delay = nominal_start + target_elapsed - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            elapsed = time.monotonic() - nominal_start
            sample = {"index": index, "elapsed_s": round(elapsed, 2),
                      "local_epoch": round(time.time(), 2)}
            try:
                p = subprocess.run(
                    [args.plink, "-ssh", "-batch", "-hostkey", args.hostkey,
                     "-pw", password, args.target, "/usr/bin/python3.7 -B -"],
                    input=REMOTE_CODE.encode("utf-8"), stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, timeout=60)
                text = p.stdout.decode("utf-8", "replace").strip()
                sample["ssh_rc"] = p.returncode
                sample["stderr"] = p.stderr.decode("utf-8", "replace")[-500:]
                sample["remote"] = json.loads(text.splitlines()[-1]) if text else None
            except Exception as exc:
                sample["error"] = "%s: %s" % (type(exc).__name__, exc)
                sample["remote"] = None
            samples.append(sample)
            samples_file.write(json.dumps(sample, sort_keys=True) + "\n")
            samples_file.flush()
            remote = sample.get("remote") or {}
            health = remote.get("health") or {}
            print(json.dumps({
                "sample": index, "elapsed_s": sample["elapsed_s"],
                "current": remote.get("current"),
                "healthy": health.get("healthy"),
                "failure_streak": health.get("failure_streak"),
                "print_state": (remote.get("printer") or {}).get("print_state"),
                "klippy_state": (remote.get("slot2_printer") or {}).get("state"),
                "error": sample.get("error"),
            }, sort_keys=True), flush=True)

    def rem(s):
        return s.get("remote") or {}
    def ok_http(entry):
        return bool(entry) and entry.get("status") == 200
    base = rem(samples[0]) if samples else {}
    base_lost = ((base.get("klippy_log") or {}).get("lost_communication")
                 if base.get("klippy_log") else None)
    base_shutdown = ((base.get("klippy_log") or {}).get("shutdown")
                     if base.get("klippy_log") else None)
    base_loaded_mcu = ((base.get("klippy_log") or {}).get("loaded_mcu")
                       if base.get("klippy_log") else None)
    base_history = base.get("history_db_rows")
    base_slots = base.get("slot_superblocks")
    checks = {
        "all_current_rc8": all(rem(s).get("current") == "releases/rc8" for s in samples),
        "all_health_true": all((rem(s).get("health") or {}).get("healthy") is True
                               for s in samples),
        "all_health_current_rc8": all((rem(s).get("health") or {}).get("current") == "rc8"
                                      for s in samples),
        "all_ports_up": all(all((rem(s).get("moonraker_ports") or {}).get(p, {}).get("status") == 200
                                for p in ("7125", "7126", "7127", "7128"))
                            for s in samples),
        "all_ui_ok": all(all((rem(s).get("ui") or {}).get(k) == 200 for k in
                             ("root_status", "multi_machine_status",
                              "backend_machine_status", "backend_multi_status"))
                         for s in samples),
        "all_klipper_ready": all((rem(s).get("slot2_printer") or {}).get("state") == "ready"
                                 for s in samples),
        "all_printer_idle": all((rem(s).get("printer") or {}).get("print_state") == "standby"
                                for s in samples),
        "all_heaters_target_zero": all(
            (rem(s).get("printer") or {}).get("heater_bed_target") == 0 and
            (rem(s).get("printer") or {}).get("extruder_target") == 0
            for s in samples),
        "all_compat_ok": all((rem(s).get("compat_slot2") or {}).get("ok") is True and
                             ((rem(s).get("health") or {}).get("compat") or {}).get("ok") is True and
                             ((rem(s).get("health") or {}).get("compat") or {}).get("expected") is True
                             for s in samples),
        "all_serial_present": all((rem(s).get("serial") or {}).get("by_id_exists") is True
                                  for s in samples),
        "all_overlay_trusted": all(
            (rem(s).get("overlay") or {}).get("ledger_status") == "applied" and
            (rem(s).get("overlay") or {}).get("trusted_lower") is True and
            (rem(s).get("overlay") or {}).get("manifest_sha256") ==
            "866b3c71292d28c64185cbc5a3cade33c5c9d04ab5ae771fe3fb7899324a2d68" and
            (rem(s).get("manifest_merged_sha256") or "").startswith("866b3c71292d28c6")
            for s in samples),
        "no_trial_pending_rejected_markers": all(
            not any((rem(s).get("markers") or {}).values()) for s in samples),
        "all_service_verify_ok": all(
            (rem(s).get("service_verify") or {}).get("ok") is True for s in samples),
        "all_slot2_identity_ok": all(
            any(sl.get("slot") == 2 and sl.get("configured") is True and
                sl.get("state") == "idle" and sl.get("ready") is True and
                sl.get("klipper_processes") == 1 and sl.get("uds_exists") is True
                for sl in ((rem(s).get("service_verify") or {}).get("slots") or []))
            for s in samples),
        "no_klipper_communication_loss": all(
            (rem(s).get("klippy_log") or {}).get("lost_communication") == base_lost and
            (rem(s).get("klippy_log") or {}).get("shutdown") == base_shutdown and
            (rem(s).get("klippy_log") or {}).get("loaded_mcu") == base_loaded_mcu
            for s in samples),
        "history_counts_unchanged": all(
            rem(s).get("history_db_rows") == base_history for s in samples),
        "slot_superblocks_unchanged": all(
            rem(s).get("slot_superblocks") == base_slots for s in samples),
        "runtime_ready_active_rc8": all(
            "release=releases/rc8" in (rem(s).get("runtime_ready") or "")
            for s in samples),
        "no_sample_errors": all(s.get("remote") is not None and not s.get("error")
                               for s in samples),
    }
    summary = {
        "schema": "sonicpad-phase3n-c-stability/1",
        "target": args.target,
        "planned_duration_s": planned,
        "interval_s": args.interval,
        "sample_count": len(samples),
        "start_epoch": round(started, 2),
        "end_epoch": round(time.time(), 2),
        "actual_duration_s": round(time.time() - started, 2),
        "checks": checks,
        "ok": all(checks.values()),
        "first": {
            "current": base.get("current"),
            "health": base.get("health"),
            "slot2_printer": base.get("slot2_printer"),
            "printer": base.get("printer"),
            "compat_slot2": base.get("compat_slot2"),
            "serial": base.get("serial"),
            "overlay": base.get("overlay"),
            "moonraker_ports": base.get("moonraker_ports"),
            "history_db_rows": base.get("history_db_rows"),
            "history_api": base.get("history_api"),
            "ui": base.get("ui"),
            "proxy": base.get("proxy"),
            "builder": base.get("builder"),
            "runtime_ready": base.get("runtime_ready"),
            "slot_superblocks": base.get("slot_superblocks"),
        },
        "last": {
            "current": rem(samples[-1]).get("current") if samples else None,
            "health": rem(samples[-1]).get("health") if samples else None,
            "slot2_printer": rem(samples[-1]).get("slot2_printer") if samples else None,
            "printer": rem(samples[-1]).get("printer") if samples else None,
            "compat_slot2": rem(samples[-1]).get("compat_slot2") if samples else None,
            "serial": rem(samples[-1]).get("serial") if samples else None,
            "moonraker_ports": rem(samples[-1]).get("moonraker_ports") if samples else None,
            "history_db_rows": rem(samples[-1]).get("history_db_rows") if samples else None,
            "runtime_ready": rem(samples[-1]).get("runtime_ready") if samples else None,
            "klippy_log": rem(samples[-1]).get("klippy_log") if samples else None,
        },
        "min_udisk_free_bytes": min([s.get("remote", {}).get("udisk_free_bytes")
                                     for s in samples if s.get("remote") and
                                     s["remote"].get("udisk_free_bytes") is not None] or [None]),
        "min_overlay_free_bytes": min([s.get("remote", {}).get("overlay_free_bytes")
                                       for s in samples if s.get("remote") and
                                       s["remote"].get("overlay_free_bytes") is not None] or [None]),
        "samples_path": "stability-samples.jsonl",
    }
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n",
                            encoding="utf-8", newline="\n")
    print(json.dumps({"ok": summary["ok"], "checks": checks,
                      "sample_count": len(samples),
                      "actual_duration_s": summary["actual_duration_s"]},
                     sort_keys=True), flush=True)
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
