#!/usr/bin/env python3
"""Audit-only isolated lab for OrcaSlicer M25 pause + Moonraker Resume.

Uses the pinned RC9 Klipper/Moonraker release inside a disposable ARM64 chroot
with the stock ARM64 host-MCU simulator.  No physical hardware or network is
used.  Proves whether a G-code M25 pause is resumable through the standard
Moonraker/touchscreen pause_resume endpoint and records the Klipper response.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3o_rc9_rehearsals as rehearsal  # noqa: E402
from phase3o_rc9_service_lab import http_json, wait_for  # noqa: E402


def state(port):
    q = http_json(port, "/printer/objects/query?print_stats&virtual_sdcard&pause_resume")
    try:
        s = q["json"]["result"]["status"]
        return {
            "print_stats": {k: s.get("print_stats", {}).get(k) for k in
                            ("state", "filename", "print_duration", "total_duration")},
            "virtual_sdcard": {k: s.get("virtual_sdcard", {}).get(k) for k in
                               ("is_active", "file_position", "file_size", "progress")},
            "pause_resume": s.get("pause_resume"),
        }
    except Exception:
        return q


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rootfs", required=True)
    ap.add_argument("--release", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--port", type=int, default=7125)
    ap.add_argument("--timeout", type=float, default=180.0)
    args = ap.parse_args(argv)
    manifest = rehearsal.read_json(
        Path(args.rootfs) / "usr/lib/sonicpad/overlay-managed/current/manifest.json")
    sb = rehearsal.Sandbox(args.rootfs, args.work, "pause_lab",
                           inputs=args.inputs, manifest=manifest)
    result = {"schema": "sonicpad-phase3q-rc10-m25-lab/1",
              "network_isolation": "caller must provide loopback-only network namespace",
              "steps": {}}
    children = {}
    release_mount = None
    try:
        sb.setup()
        release_mount = sb.merged / "opt/phase3n-release"
        release_mount.mkdir(parents=True, exist_ok=True)
        r = rehearsal.run(["mount", "-o", "bind,ro",
                           Path(args.release).resolve(), release_mount])
        if r["returncode"] != 0:
            raise RuntimeError("release bind mount failed: " + r["stderr"])
        udisk = sb.udisk()
        for d in ("printer_config", "printer_logs",
                  ".sonicpad_moonraker/slot1/database",
                  ".sonicpad_moonraker/slot1/config",
                  ".sonicpad_moonraker/slot1/logs",
                  ".sonicpad_moonraker/slot1/gcodes",
                  ".sonicpad_moonraker/slot1/comms",
                  ".sonicpad_moonraker/slot1/certs",
                  ".crealityprint/upload"):
            (udisk / d).mkdir(parents=True, exist_ok=True)
        (udisk / "printer_config/printer.cfg").write_text(
            "[mcu]\nserial: /tmp/klipper_host_mcu\n\n"
            "[printer]\nkinematics: none\nmax_velocity: 300\n"
            "max_accel: 3000\n\n"
            "[virtual_sdcard]\npath: /mnt/UDISK/.crealityprint/upload\n\n"
            "[pause_resume]\n[display_status]\n", encoding="utf-8")
        (udisk / "printer_config/moonraker.conf").write_text(
            "[server]\nhost: 127.0.0.1\nport: %d\n"
            "klippy_uds_address: /tmp/klippy_uds\n\n"
            "[authorization]\ntrusted_clients:\n  127.0.0.1\n  ::1\n"
            "cors_domains:\n  http://127.0.0.1:8000\n\n"
            "[file_manager]\nconfig_path: /mnt/UDISK/printer_config\n"
            "log_path: /mnt/UDISK/printer_logs\n\n"
            "[data_store]\ntemperature_store_size: 600\n"
            "gcode_store_size: 1000\n\n"
            "[machine]\nprovider: none\nvalidate_service: False\n"
            "validate_config: False\n\n[history]\n[octoprint_compat]\n"
            % args.port, encoding="utf-8")
        (udisk / ".crealityprint/upload/rc10-m25-pause.gcode").write_text(
            "G4 P1\n" * 80 + "M25\n" + "G4 P1\n" * 200000, encoding="utf-8")
        env = {
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root",
            "TMPDIR": "/tmp", "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1", "LANG": "C",
            "LD_LIBRARY_PATH": "/opt/phase3n-release/lib:/lib:/usr/lib",
        }

        def launch(name, argv_in, extra_env=None):
            e = dict(env)
            if extra_env:
                e.update(extra_env)
            log_path = Path(args.work) / "pause_lab/logs" / (name + ".log")
            log_path.parent.mkdir(parents=True, exist_ok=True)
            fh = open(str(log_path), "wb")
            proc = subprocess.Popen(
                ["chroot", str(sb.merged)] + [str(x) for x in argv_in],
                env=e, stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT)
            fh.close()
            children[name] = proc
            return proc

        launch("host_mcu", ["/usr/bin/klipper_mcu", "-r"])
        deadline = time.time() + 30
        while time.time() < deadline:
            if (sb.merged / "tmp/klipper_host_mcu").exists():
                break
            time.sleep(0.5)
        klipper_env = {
            "PYTHONPATH": "/usr/lib/sonicpad/klipper_compat:"
                          "/opt/phase3n-release/site/guard:"
                          "/opt/phase3n-release/site/klipper:"
                          "/opt/phase3n-release/site/python-can",
        }
        launch("klipper", [
            "/opt/phase3n-release/python/bin/python3.12",
            "/opt/phase3n-release/klipper/klippy/klippy.py",
            "/mnt/UDISK/printer_config/printer.cfg",
            "-d", "/opt/phase3n-release/dict/klipper.dict",
            "-o", "/mnt/UDISK/printer_logs/klipper.devicestate",
            "-a", "/tmp/klippy_uds", "-I", "/tmp/klippy_input",
            "-l", "/mnt/UDISK/printer_logs/klipper.log",
        ], klipper_env)
        deadline = time.time() + args.timeout
        while time.time() < deadline and not (sb.merged / "tmp/klippy_uds").exists():
            if children["klipper"].poll() is not None:
                break
            time.sleep(1.0)
        moon_env = {
            "PYTHONPATH": "/usr/lib/sonicpad/moonraker_compat:"
                          "/opt/phase3n-release/site/guard:"
                          "/opt/phase3n-release/site/moonraker:"
                          "/opt/phase3n-release/moonraker",
            "SSL_CERT_FILE": "/opt/phase3n-release/site/moonraker/certifi/cacert.pem",
            "REQUESTS_CA_BUNDLE": "/opt/phase3n-release/site/moonraker/certifi/cacert.pem",
        }
        launch("moonraker", [
            "/opt/phase3n-release/python/bin/python3.12",
            "/opt/phase3n-release/moonraker/moonraker/moonraker.py",
            "-d", "/mnt/UDISK/.sonicpad_moonraker/slot1",
            "-c", "/mnt/UDISK/printer_config/moonraker.conf",
            "-l", "/mnt/UDISK/printer_logs/moonraker.log",
        ], moon_env)
        info = wait_for(args.port, "/server/info",
                        lambda d: (d.get("result") or {}).get("klippy_state") == "ready",
                        timeout=args.timeout)
        result["klippy_ready"] = bool(info.get("ok"))
        result["processes_alive"] = {n: p.poll() is None for n, p in children.items()}
        if not info.get("ok"):
            raise RuntimeError("Klipper/Moonraker did not become ready")
        start = http_json(args.port, "/printer/print/start?filename=rc10-m25-pause.gcode",
                          method="POST")
        result["steps"]["start"] = start
        deadline = time.time() + 30
        seen = None
        while time.time() < deadline:
            seen = state(args.port)
            if seen.get("print_stats", {}).get("state") == "paused":
                break
            time.sleep(0.5)
        result["steps"]["after_m25"] = seen
        resume = http_json(args.port, "/printer/print/resume", method="POST")
        deadline = time.time() + 10
        while time.time() < deadline:
            resumed = state(args.port)
            if resumed.get("print_stats", {}).get("state") in ("printing", "complete"):
                break
            time.sleep(0.5)
        result["steps"]["resume_after_m25"] = resume
        result["steps"]["after_standard_resume"] = state(args.port)
        klog = (udisk / "printer_logs/klipper.log").read_text("utf-8", "replace")
        result["steps"]["klipper_resume_abort_seen"] = (
            "Print is not paused, resume aborted" in klog)
        result["steps"]["klipper_response_lines"] = [
            ln for ln in klog.splitlines()
            if "Print is not paused" in ln or "pause" in ln.lower()][-15:]
        # A second resume while printing must fail visibly and leave the print
        # running (no restart / no silent success).
        second_resume = http_json(args.port, "/printer/print/resume", method="POST")
        result["steps"]["resume_while_printing"] = second_resume
        result["steps"]["after_invalid_resume"] = state(args.port)
        standard_pause = http_json(args.port, "/printer/print/pause", method="POST")
        deadline = time.time() + 10
        while time.time() < deadline:
            paused = state(args.port)
            if paused.get("print_stats", {}).get("state") == "paused":
                break
            time.sleep(0.5)
        result["steps"]["standard_pause"] = standard_pause
        result["steps"]["after_standard_pause"] = state(args.port)
        standard_resume = http_json(args.port, "/printer/print/resume", method="POST")
        deadline = time.time() + 10
        while time.time() < deadline:
            resumed2 = state(args.port)
            if resumed2.get("print_stats", {}).get("state") in ("printing", "complete"):
                break
            time.sleep(0.5)
        result["steps"]["standard_resume"] = standard_resume
        result["steps"]["after_standard_pause_resume"] = state(args.port)
        result["steps"]["cancel"] = http_json(
            args.port, "/printer/print/cancel", method="POST")
        time.sleep(1.0)
        result["steps"]["after_cancel"] = state(args.port)
        events_path = udisk / "sonicpad/state/print-events-slot1.jsonl"
        result["steps"]["local_events"] = (
            events_path.read_text("utf-8", "replace")[-4000:]
            if events_path.is_file() else None)
        complete = (
            result["steps"]["after_m25"]["print_stats"]["state"] == "paused"
            and result["steps"]["after_m25"]["pause_resume"]["is_paused"] is True
            and result["steps"]["resume_after_m25"].get("status") == 200
            and result["steps"]["after_standard_resume"]["print_stats"]["state"] in ("printing", "complete")
            and not result["steps"]["klipper_resume_abort_seen"]
            and result["steps"]["after_standard_resume"]["virtual_sdcard"]["file_position"]
                > result["steps"]["after_m25"]["virtual_sdcard"]["file_position"]
            and result["steps"]["resume_while_printing"].get("status") != 200
            and result["steps"]["after_invalid_resume"]["print_stats"]["state"] == "printing"
            and result["steps"]["after_standard_pause"]["print_stats"]["state"] == "paused"
            and result["steps"]["after_standard_pause"]["pause_resume"]["is_paused"] is True
            and result["steps"]["standard_resume"].get("status") == 200
            and result["steps"]["after_standard_pause_resume"]["print_stats"]["state"] in ("printing", "complete")
            and result["steps"]["after_cancel"]["print_stats"]["state"] == "cancelled"
        )
        result["ok"] = bool(complete)
        result["conclusion"] = (
            "M25 now enters pause_resume state; Moonraker/touchscreen resume "
            "continues at the correct position, invalid resume returns an error "
            "and does not restart SD, standard pause/resume and cancel work." if complete else
            "Experimental result did not match the expected transition set; inspect steps.")
        Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                                  encoding="utf-8")
        print(json.dumps({"ok": result["ok"], "conclusion": result["conclusion"]},
                         sort_keys=True))
        return 0 if result["ok"] else 2
    finally:
        for name, proc in children.items():
            if proc.poll() is None:
                proc.terminate()
        time.sleep(1.0)
        for name, proc in children.items():
            if proc.poll() is None:
                proc.kill()
        if release_mount is not None:
            rehearsal.run(["umount", str(release_mount)])


if __name__ == "__main__":
    sys.exit(main())
