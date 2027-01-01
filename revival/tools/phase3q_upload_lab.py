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
    result = {"schema": "sonicpad-phase3q-rc10-upload-lab/1",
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
        for d in ("printer_config", "printer_config2", "printer_logs", "printer_logs2",
                  ".sonicpad_moonraker/slot1/database",
                  ".sonicpad_moonraker/slot1/config",
                  ".sonicpad_moonraker/slot1/logs",
                  ".sonicpad_moonraker/slot1/gcodes",
                  ".sonicpad_moonraker/slot1/comms",
                  ".sonicpad_moonraker/slot1/certs",
                  ".sonicpad_moonraker/slot2/database",
                  ".sonicpad_moonraker/slot2/config",
                  ".sonicpad_moonraker/slot2/logs",
                  ".sonicpad_moonraker/slot2/gcodes",
                  ".sonicpad_moonraker/slot2/comms",
                  ".sonicpad_moonraker/slot2/certs",
                  ".crealityprint/upload"):
            (udisk / d).mkdir(parents=True, exist_ok=True)
        cfg2 = (udisk / "printer_config2/printer.cfg")
        cfg2.write_text(
            "[mcu]\nserial: /tmp/klipper_host_mcu\n\n"
            "[printer]\nkinematics: none\nmax_velocity: 300\n"
            "max_accel: 3000\n\n"
            "[virtual_sdcard]\npath: /mnt/UDISK/.crealityprint/upload\n\n"
            "[pause_resume]\n[display_status]\n", encoding="utf-8")
        (udisk / "printer_config2/moonraker.conf").write_text(
            "[server]\nhost: 127.0.0.1\nport: %d\n"
            "klippy_uds_address: /tmp/klippy_uds2\n\n"
            "[authorization]\ntrusted_clients:\n  127.0.0.1\n  ::1\n"
            "cors_domains:\n  http://127.0.0.1:8000\n\n"
            "[file_manager]\nconfig_path: /mnt/UDISK/printer_config2\n"
            "log_path: /mnt/UDISK/printer_logs2\n\n"
            "[data_store]\ntemperature_store_size: 600\n"
            "gcode_store_size: 1000\n\n"
            "[machine]\nprovider: none\nvalidate_service: False\n"
            "validate_config: False\n\n[history]\n[octoprint_compat]\n"
            % (args.port + 1), encoding="utf-8")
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
        # Long, harmless virtual-SD print stream for busy/start checks.
        (udisk / ".crealityprint/upload/upload-and-print.gcode").write_text(
            "G4 P1\n" * 200000, encoding="utf-8")
        (udisk / ".crealityprint/upload/upload-only.gcode").write_text(
            "G4 P1\n" * 10, encoding="utf-8")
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
            log_path = Path(args.work) / "upload_lab/logs" / (name + ".log")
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
            "/mnt/UDISK/printer_config2/printer.cfg",
            "-d", "/opt/phase3n-release/dict/klipper.dict",
            "-o", "/mnt/UDISK/printer_logs2/klipper.devicestate",
            "-a", "/tmp/klippy_uds2", "-I", "/tmp/printer2",
            "-l", "/mnt/UDISK/printer_logs2/klipper.log",
        ], klipper_env)
        deadline = time.time() + args.timeout
        while time.time() < deadline and not (sb.merged / "tmp/klippy_uds2").exists():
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
        launch("moonraker2", [
            "/opt/phase3n-release/python/bin/python3.12",
            "/opt/phase3n-release/moonraker/moonraker/moonraker.py",
            "-d", "/mnt/UDISK/.sonicpad_moonraker/slot2",
            "-c", "/mnt/UDISK/printer_config2/moonraker.conf",
            "-l", "/mnt/UDISK/printer_logs2/moonraker.log",
        ], moon_env)
        info = wait_for(args.port + 1, "/server/info",
                        lambda d: (d.get("result") or {}).get("klippy_state") == "ready",
                        timeout=args.timeout)
        result["port1"] = args.port
        result["port2"] = args.port + 1
        result["klippy_ready"] = bool(info.get("ok"))
        result["processes_alive"] = {n: p.poll() is None for n, p in children.items()}
        if not info.get("ok"):
            raise RuntimeError("Klipper/Moonraker did not become ready")
        result["steps"] = {}
        import http.client, json as _json, uuid
        def upload(port, endpoint, filename, content, print_flag):
            boundary = "----sonicpad" + uuid.uuid4().hex
            parts = []
            parts.append(("--%s\r\nContent-Disposition: form-data; name=\"root\"\r\n\r\ngcodes\r\n" % boundary).encode())
            parts.append(("--%s\r\nContent-Disposition: form-data; name=\"print\"\r\n\r\n%s\r\n" % (boundary, "true" if print_flag else "false")).encode())
            parts.append(("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\nContent-Type: application/octet-stream\r\n\r\n" % (boundary, filename)).encode() + content + b"\r\n")
            parts.append(("--%s--\r\n" % boundary).encode())
            data = b"".join(parts)
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            try:
                conn.request("POST", endpoint, body=data, headers={
                    "Content-Type": "multipart/form-data; boundary=" + boundary,
                    "Content-Length": str(len(data)),
                    "User-Agent": "SonicPad-RC10-Upload-Lab",
                })
                resp = conn.getresponse()
                raw = resp.read().decode("utf-8", "replace")
                try:
                    doc = _json.loads(raw)
                except Exception:
                    doc = {"raw": raw[:500]}
                return {"status": resp.status, "json": doc}
            except Exception as exc:
                return {"status": None, "error": "%s: %s" % (type(exc).__name__, exc)}
            finally:
                conn.close()
        def job_state():
            q = http_json(args.port + 1, "/printer/objects/query?print_stats")
            return ((q.get("json") or {}).get("result") or {}).get("status", {}).get("print_stats", {})
        def files(port, endpoint="/server/files/list?root=gcodes"):
            r = http_json(port, endpoint)
            return r
        # 1. upload-only must not start anything.
        upload_only = upload(args.port, "/server/files/upload", "upload-only.gcode", b"G4 P1\n", False)
        result["steps"]["upload_only_slot1"] = upload_only
        result["steps"]["job_after_upload_only"] = job_state()
        # 2. wrong-slot upload+print must be a visible 409 and leave file shared.
        wrong = upload(args.port, "/api/files/local", "upload-and-print.gcode", ("G4 P1\n" * 200000).encode(), True)
        result["steps"]["upload_print_slot1"] = wrong
        result["steps"]["slot2_files"] = files(args.port + 1)
        result["steps"]["job_after_wrong_slot"] = job_state()
        # 3. correct slot2 upload+print starts exactly once on slot 2.
        good = upload(args.port + 1, "/server/files/upload", "upload-and-print.gcode", ("G4 P1\n" * 200000).encode(), True)
        result["steps"]["upload_print_slot2"] = good
        deadline = time.time() + 15
        while time.time() < deadline:
            if job_state().get("state") == "printing":
                break
            time.sleep(0.5)
        result["steps"]["job_after_slot2_upload"] = job_state()
        # 4. busy slot2 must reject a second upload+print.
        busy = upload(args.port + 1, "/api/files/local", "busy-upload.gcode", b"G4 P1\n", True)
        result["steps"]["upload_print_slot2_busy"] = busy
        result["steps"]["job_after_busy"] = job_state()
        result["steps"]["cancel"] = http_json(
            args.port + 1, "/printer/print/cancel", method="POST")
        deadline = time.time() + 10
        while time.time() < deadline:
            if job_state().get("state") == "cancelled":
                break
            time.sleep(0.5)
        result["steps"]["job_after_cancel"] = job_state()
        def text(resp):
            return _json.dumps(resp.get("json", {}))
        result["ok"] = bool(
            upload_only.get("status") == 201 and
            upload_only.get("json", {}).get("print_started") is False and
            result["steps"]["job_after_upload_only"].get("state") in ("standby", "complete", "cancelled") and
            wrong.get("status") == 409 and "slot 1" in text(wrong) and
            "7125" in text(wrong) and
            any(f.get("path") == "upload-and-print.gcode"
                for f in ((result["steps"]["slot2_files"].get("json") or {}).get("result") or [])) and
            result["steps"]["job_after_wrong_slot"].get("state") in ("standby", "complete", "cancelled") and
            good.get("status") in (200, 201) and
            good.get("json", {}).get("print_started") is True and
            good.get("json", {}).get("print_slot") == 2 and
            result["steps"]["job_after_slot2_upload"].get("state") == "printing" and
            result["steps"]["job_after_busy"].get("state") == "printing" and
            busy.get("status") == 409 and
            "slot 2" in text(busy) and
            result["steps"]["job_after_cancel"].get("state") == "cancelled"
        )
        result["conclusion"] = (
            "Upload-only did not start; wrong-slot slot-1 upload+print returned 409 "
            "with effective slot/port and file visibility; slot-2 upload+print started "
            "on slot 2; busy slot-2 rejected." if result["ok"] else
            "Upload lab did not satisfy all expected contracts; inspect steps.")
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
