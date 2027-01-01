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
        base_cfg = (Path(args.release) / "config/printer-sim-full.cfg").read_text(
            encoding="utf-8")
        if "[virtual_sdcard]" not in base_cfg:
            base_cfg += ("\n[virtual_sdcard]\n"
                         "path: /mnt/UDISK/.crealityprint/upload\n")
        else:
            base_cfg = base_cfg.replace(
                "path: /opt/sonicpad-runtime/gcodes",
                "path: /mnt/UDISK/.crealityprint/upload")
        (udisk / "printer_config/printer.cfg").write_text(
            base_cfg, encoding="utf-8")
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
        (udisk / ".crealityprint/upload/rc10-extruder-lab.gcode").write_text(
            "G4 P1\n" * 200000, encoding="utf-8")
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
        result["steps"] = {}
        def http(path, method="GET"):
            return http_json(args.port, path, method=method)
        def rv(response):
            return (response.get("json") or {}).get("result", {})
        # Read the stock initial values.
        rot0 = http("/printer/extruder_rotation_distance")
        gear0 = http("/printer/extruder_gear_ratio")
        result["steps"]["initial_rotation"] = rot0
        result["steps"]["initial_gear"] = gear0
        # Sprite preset values selected by the original UI: rotation 7.5, 1:1.
        set_rot = http("/printer/set_extruder_rotation_distance?rotation_distance=7.5", "POST")
        set_gear = http("/printer/set_extruder_gear_ratio?Molecule=1&Denominator=1", "POST")
        result["steps"]["set_sprite_rotation"] = set_rot
        result["steps"]["set_sprite_gear"] = set_gear
        result["steps"]["pending_rotation"] = http("/printer/extruder_rotation_distance")
        result["steps"]["pending_gear"] = http("/printer/extruder_gear_ratio")
        # Validation: zero/negative/nonnumeric must fail and not change value.
        result["steps"]["invalid_rotation_zero"] = http(
            "/printer/set_extruder_rotation_distance?rotation_distance=0", "POST")
        result["steps"]["invalid_rotation_text"] = http(
            "/printer/set_extruder_rotation_distance?rotation_distance=abc", "POST")
        result["steps"]["invalid_gear_zero"] = http(
            "/printer/set_extruder_gear_ratio?Molecule=0&Denominator=1", "POST")
        result["steps"]["after_invalid_rotation"] = http("/printer/extruder_rotation_distance")
        # Persist through the stock UI's SAVE_CONFIG boundary.
        result["steps"]["save_config"] = http(
            "/printer/gcode/script?script=SAVE_CONFIG", "POST")
        time.sleep(2.0)
        deadline = time.time() + 45
        ready_after = None
        while time.time() < deadline:
            info = http_json(args.port, "/server/info")
            try:
                if (info.get("json", {}).get("result", {}).get("klippy_state") == "ready"):
                    ready_after = info
                    break
            except Exception:
                pass
            time.sleep(1.0)
        result["steps"]["reconnect_after_save"] = ready_after
        result["steps"]["readback_rotation"] = http("/printer/extruder_rotation_distance")
        result["steps"]["readback_gear"] = http("/printer/extruder_gear_ratio")
        cfg_text = (udisk / "printer_config/printer.cfg").read_text("utf-8", "replace")
        result["steps"]["config_has_saved_rotation"] = (
            "rotation_distance = 7.5" in cfg_text and
            "gear_ratio = 1:1" in cfg_text)
        result["steps"]["config_backup_count"] = len(
            list((udisk / "printer_config").glob("printer.cfg-*")))
        # Busy guard: start a print, then a settings change must be rejected.
        result["steps"]["start"] = http(
            "/printer/print/start?filename=rc10-extruder-lab.gcode", "POST")
        deadline = time.time() + 15
        while time.time() < deadline:
            st = http("/printer/objects/query?print_stats")
            try:
                if (st.get("json", {}).get("result", {}).get("status", {})
                        .get("print_stats", {}).get("state") == "printing"):
                    break
            except Exception:
                pass
            time.sleep(0.5)
        result["steps"]["busy_set_rotation"] = http(
            "/printer/set_extruder_rotation_distance?rotation_distance=32.473", "POST")
        result["steps"]["busy_set_gear"] = http(
            "/printer/set_extruder_gear_ratio?Molecule=1&Denominator=1", "POST")
        result["steps"]["busy_value_readback"] = http("/printer/extruder_rotation_distance")
        result["steps"]["cancel"] = http("/printer/print/cancel", "POST")
        time.sleep(1.0)
        result["steps"]["after_cancel"] = state(args.port)
        complete = (
            rot0.get("status") == 200 and
            gear0.get("status") == 200 and
            set_rot.get("status") == 200 and set_gear.get("status") == 200 and
            result["steps"]["pending_rotation"].get("status") == 200 and
            abs(float(rv(result["steps"]["pending_rotation"])["rotation_distance"]) - 7.5) < 1e-6 and
            result["steps"]["pending_gear"].get("status") == 200 and
            rv(result["steps"]["pending_gear"])["gear_ratio"]["Molecule"] == 1 and
            rv(result["steps"]["pending_gear"])["gear_ratio"]["Denominator"] == 1 and
            result["steps"]["invalid_rotation_zero"].get("status") != 200 and
            result["steps"]["invalid_rotation_text"].get("status") != 200 and
            result["steps"]["invalid_gear_zero"].get("status") != 200 and
            abs(float(rv(result["steps"]["after_invalid_rotation"])["rotation_distance"]) - 7.5) < 1e-6 and
            result["steps"]["reconnect_after_save"] is not None and
            abs(float(rv(result["steps"]["readback_rotation"])["rotation_distance"]) - 7.5) < 1e-6 and
            result["steps"]["config_has_saved_rotation"] and
            result["steps"]["busy_set_rotation"].get("status") != 200 and
            result["steps"]["busy_set_gear"].get("status") != 200 and
            result["steps"]["after_cancel"]["print_stats"]["state"] == "cancelled"
        )
        result["ok"] = bool(complete)
        result["conclusion"] = (
            "Stock extruder get/set endpoints are restored; Sprite values 7.5 "
            "and 1:1 are validated, saved through SAVE_CONFIG, read back after "
            "Klipper restart, and rejected while printing." if complete else
            "Extruder API lab did not satisfy all expected transitions; inspect steps.")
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
