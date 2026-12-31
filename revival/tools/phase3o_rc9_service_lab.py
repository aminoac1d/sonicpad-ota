#!/usr/bin/env python3
"""Isolated ARM64 service/API lab for the RC9 consolidated candidate.

Root-only disposable chroot.  Starts the stock ARM64 host-MCU simulator,
the pinned Klipper and Moonraker from the staged RC9 release, then exercises
local Moonraker APIs over loopback: server info, object query, history
compatibility endpoints and a simulated virtual-SD print with pause/resume/
cancel.  No physical printer, GPIO, camera, MCU hardware, cloud account, USB
or block device is used.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3o_rc9_rehearsals as rehearsal  # noqa: E402


def http_json(port, path, method="GET", timeout=5.0):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path),
                                 method=method)
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            return {"ok": True, "status": resp.status,
                    "seconds": round(time.time() - started, 3),
                    "json": json.loads(body)}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        return {"ok": False, "status": exc.code, "error": body[:1000]}
    except Exception as exc:
        return {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}


def wait_for(port, path, predicate, timeout=180.0, interval=1.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = http_json(port, path, timeout=3.0)
        try:
            if last.get("ok") and predicate(last.get("json") or {}):
                return last
        except Exception:
            pass
        time.sleep(interval)
    return last


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rootfs", required=True)
    ap.add_argument("--release", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--port", type=int, default=7125)
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--network-isolated", action="store_true",
                    help="record that the caller ran this lab in a loopback-only network namespace")
    args = ap.parse_args(argv)
    manifest = rehearsal.read_json(
        Path(args.rootfs) / "usr/lib/sonicpad/overlay-managed/current/manifest.json")
    sb = rehearsal.Sandbox(args.rootfs, args.work, "service_lab",
                           inputs=args.inputs, manifest=manifest)
    result = {"schema": "sonicpad-phase3o-rc9-service-lab/1",
              "kind": "isolated-arm64-service-lab",
              "network_isolation": (
                  "unshare -n network namespace with loopback only; no external interface"
                  if args.network_isolated else "caller network namespace (not asserted)")}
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
        for d in ("printer_config", "printer_logs", "printer_config2",
                  "printer_config3", "printer_config4",
                  ".sonicpad_moonraker/slot1/database",
                  ".sonicpad_moonraker/slot1/config",
                  ".sonicpad_moonraker/slot1/logs",
                  ".sonicpad_moonraker/slot1/gcodes",
                  ".sonicpad_moonraker/slot1/comms",
                  ".sonicpad_moonraker/slot1/certs",
                  ".crealityprint/upload"):
            (udisk / d).mkdir(parents=True, exist_ok=True)
        for slot in (2, 3, 4):
            for sub in ("database", "config", "logs", "gcodes", "comms", "certs"):
                (udisk / (".sonicpad_moonraker/slot%d/%s" % (slot, sub))).mkdir(
                    parents=True, exist_ok=True)
        printer_cfg = udisk / "printer_config/printer.cfg"
        printer_cfg.write_text(
            "[mcu]\nserial: /tmp/klipper_host_mcu\n\n"
            "[printer]\nkinematics: none\nmax_velocity: 300\n"
            "max_accel: 3000\n\n"
            "[virtual_sdcard]\npath: /mnt/UDISK/.crealityprint/upload\n\n"
            "[pause_resume]\n[display_status]\n", encoding="utf-8")
        moon_cfg = udisk / "printer_config/moonraker.conf"
        moon_cfg.write_text(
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
        gcode = udisk / ".crealityprint/upload/rc9-lab-dwell.gcode"
        # A long simulated command stream keeps virtual_sdcard actively
        # printing long enough for the real Moonraker pause/resume/cancel
        # endpoints to be observed; no heater or physical pin is configured.
        gcode.write_text("".join("G4 P1\n" for _ in range(200000)),
                         encoding="utf-8")
        env = {
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
            "HOME": "/root", "TMPDIR": "/tmp",
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
            "LANG": "C",
            "LD_LIBRARY_PATH": "/opt/phase3n-release/lib:/lib:/usr/lib",
        }

        def launch(name, argv_in, extra_env=None):
            e = dict(env)
            if extra_env:
                e.update(extra_env)
            log_path = Path(args.work) / "service_lab" / "logs" / (name + ".log")
            log_path.parent.mkdir(parents=True, exist_ok=True)
            fh = open(str(log_path), "wb")
            proc = subprocess.Popen(
                ["chroot", str(sb.merged)] + [str(x) for x in argv_in],
                env=e, stdin=subprocess.DEVNULL, stdout=fh,
                stderr=subprocess.STDOUT)
            fh.close()
            children[name] = proc
            return proc

        result["launch"] = {}
        launch("host_mcu", ["/usr/bin/klipper_mcu", "-r"])
        deadline = time.time() + 30
        while time.time() < deadline:
            if (sb.merged / "tmp/klipper_host_mcu").exists():
                break
            time.sleep(0.5)
        result["launch"]["host_mcu"] = {
            "pty_link": (str((sb.merged / "tmp/klipper_host_mcu").resolve())
                         if (sb.merged / "tmp/klipper_host_mcu").exists() else None),
            "alive": children["host_mcu"].poll() is None,
        }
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
            "-a", "/tmp/klippy_uds",
            "-I", "/tmp/klippy_input",
            "-l", "/mnt/UDISK/printer_logs/klipper.log",
        ], klipper_env)
        deadline = time.time() + args.timeout
        uds_ready = False
        while time.time() < deadline:
            if (sb.merged / "tmp/klippy_uds").exists():
                uds_ready = True
                break
            if children["klipper"].poll() is not None:
                break
            time.sleep(1.0)
        result["klipper_uds_ready"] = uds_ready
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
        extra_slots = []
        for slot in (2, 3, 4):
            port = args.port + slot - 1
            cfg_dir = udisk / ("printer_config%d" % slot)
            cfg_path = cfg_dir / "moonraker.conf"
            cfg_path.write_text(
                "[server]\nhost: 127.0.0.1\nport: %d\n"
                "klippy_uds_address: /tmp/klippy_uds%d\n\n"
                "[authorization]\ntrusted_clients:\n  127.0.0.1\n  ::1\n"
                "cors_domains:\n  http://127.0.0.1:8000\n\n"
                "[file_manager]\nconfig_path: /mnt/UDISK/printer_config%d\n"
                "log_path: /mnt/UDISK/printer_logs%d\n\n"
                "[data_store]\ntemperature_store_size: 600\n"
                "gcode_store_size: 1000\n\n"
                "[machine]\nprovider: none\nvalidate_service: False\n"
                "validate_config: False\n\n[history]\n[octoprint_compat]\n"
                % (port, slot, slot, slot), encoding="utf-8")
            launch("moonraker%d" % slot, [
                "/opt/phase3n-release/python/bin/python3.12",
                "/opt/phase3n-release/moonraker/moonraker/moonraker.py",
                "-d", "/mnt/UDISK/.sonicpad_moonraker/slot%d" % slot,
                "-c", "/mnt/UDISK/printer_config%d/moonraker.conf" % slot,
                "-l", "/mnt/UDISK/printer_logs%d/moonraker.log" % slot,
            ], moon_env)
            extra_slots.append((slot, port, "moonraker%d" % slot))
        info = wait_for(
            args.port, "/server/info",
            lambda doc: (doc.get("result") or {}).get("klippy_state") == "ready",
            timeout=args.timeout, interval=1.0)
        result["server_info"] = info
        result["extra_slots"] = {}
        for slot, port, name in extra_slots:
            deadline = time.time() + args.timeout
            doc = None
            while time.time() < deadline:
                doc = http_json(port, "/server/info")
                if doc.get("ok"):
                    break
                if children[name].poll() is not None:
                    break
                time.sleep(1.0)
            res = (doc or {}).get("result") if isinstance(doc, dict) else None
            result["extra_slots"][str(slot)] = {
                "port": port, "ok": bool((doc or {}).get("ok")),
                "status": (doc or {}).get("status"),
                "klippy_connected": (res or {}).get("klippy_connected"),
                "klippy_state": (res or {}).get("klippy_state"),
            }
        result["processes_alive"] = {
            name: proc.poll() is None for name, proc in children.items()}
        if info.get("ok"):
            result["objects_query"] = http_json(
                args.port, "/printer/objects/query?print_stats&virtual_sdcard&display_status")
            result["history_list_objs"] = http_json(
                args.port, "/server/history/list_objs?limit=5&order=desc")
            result["history_list"] = http_json(
                args.port, "/server/history/list?limit=5&order=desc")
            result["history_totals"] = http_json(
                args.port, "/server/history/totals")
            result["webcams_list"] = http_json(args.port, "/server/webcams/list")
            result["files_list"] = http_json(
                args.port, "/server/files/list?root=gcodes")
            result["print_control"] = {}
            start = http_json(
                args.port,
                "/printer/print/start?filename=rc9-lab-dwell.gcode",
                method="POST")
            result["print_control"]["start"] = start
            states = []
            def poll_state(seconds=8.0):
                end = time.time() + seconds
                last = None
                while time.time() < end:
                    q = http_json(
                        args.port,
                        "/printer/objects/query?print_stats&virtual_sdcard")
                    try:
                        last = q["json"]["result"]["status"]["print_stats"]["state"]
                    except Exception:
                        last = None
                    states.append({"t": round(time.time(), 3), "state": last})
                    if last in ("printing", "paused", "complete", "cancelled",
                                "error", "standby"):
                        if last != "standby":
                            break
                    time.sleep(0.5)
                return last
            result["print_control"]["state_after_start"] = poll_state(10.0)
            result["print_control"]["pause"] = http_json(
                args.port, "/printer/print/pause", method="POST")
            result["print_control"]["state_after_pause"] = poll_state(10.0)
            result["print_control"]["resume"] = http_json(
                args.port, "/printer/print/resume", method="POST")
            result["print_control"]["state_after_resume"] = poll_state(10.0)
            result["print_control"]["cancel"] = http_json(
                args.port, "/printer/print/cancel", method="POST")
            result["print_control"]["state_after_cancel"] = poll_state(10.0)
            result["print_control"]["states"] = states[-80:]
        disk = shutil.disk_usage(str(udisk))
        result["storage"] = {"total_bytes": disk.total,
                             "used_bytes": disk.used,
                             "free_bytes": disk.free}
        result["logs"] = {}
        for name in ("host_mcu", "klipper", "moonraker", "moonraker2",
                     "moonraker3", "moonraker4"):
            p = Path(args.work) / "service_lab" / "logs" / (name + ".log")
            result["logs"][name] = rehearsal.read_text(p, 8000)
        result["service_logs"] = {
            "klipper": rehearsal.read_text(udisk / "printer_logs/klipper.log", 8000),
            "moonraker": rehearsal.read_text(udisk / "printer_logs/moonraker.log", 8000),
        }
        ready = ((info.get("json") or {}).get("result") or {})
        hist = result.get("history_list_objs", {})
        hist_ok = (hist.get("ok") and isinstance(
            (hist.get("json") or {}).get("result"), dict) and
            "count" in (hist.get("json") or {}).get("result", {}))
        pc = result.get("print_control", {})
        result["ok"] = bool(
            info.get("ok") and ready.get("klippy_state") == "ready" and
            ready.get("klippy_connected") is True and
            all(result.get("processes_alive", {}).values()) and
            all(v.get("ok") for v in result.get("extra_slots", {}).values()) and
            hist_ok and
            pc.get("state_after_start") in ("printing", "paused", "complete"))
    except Exception as exc:
        result["ok"] = False
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    finally:
        for name in reversed(list(children)):
            proc = children[name]
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        if release_mount and os.path.ismount(str(release_mount)):
            rehearsal.run(["umount", str(release_mount)])
        sb.cleanup()
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                              encoding="utf-8")
    print(json.dumps({"ok": result.get("ok"),
                      "error": result.get("error"),
                      "klippy_state": ((result.get("server_info", {}).get("json") or {})
                                       .get("result") or {}).get("klippy_state"),
                      "history_ok": result.get("history_list_objs", {}).get("ok"),
                      "print": (result.get("print_control") or {}).get("state_after_start")},
                     sort_keys=True))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
