#!/usr/bin/env python3
"""Real-component Phase 3C lab integration harness.

Runs inside a disposable SonicPad RC1 rootfs chroot. It uses the active release
(private Python 3.12, real Klipper, Moonraker, builder and routing proxy), the
preserved vendor Django application and nginx, and the stock Ender-3 S1 Plus
configuration/calibration layout. Only the physical MCU is simulated by
Klipper's dictionary debug output mode; no device or network is touched.
"""
import argparse
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse

HOST = "127.0.0.1"
MODULES = {"display_status", "pause_resume", "virtual_sdcard"}
EXPECTED_MOONRAKER = "v0.11.0+985c1d0"
EXPECTED_KLIPPER = "v0.14.0+c9559fa"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_tail(path, limit=4000):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")[-limit:]
    except Exception:
        return ""


def http_request(method, port, path, body=None, headers=None, timeout=5.0,
                 host=HOST):
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        raw = None
        hdrs = dict(headers or {})
        if body is not None:
            raw = json.dumps(body).encode("utf-8") if isinstance(body, (dict, list)) else body
            if not isinstance(raw, bytes):
                raw = str(raw).encode("utf-8")
            if "Content-Type" not in hdrs:
                hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=raw, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read(4 * 1024 * 1024)
        return resp.status, dict(resp.getheaders()), data
    finally:
        conn.close()


def json_request(method, port, path, body=None, headers=None, timeout=5.0,
                 host=HOST):
    status, hdrs, data = http_request(method, port, path, body, headers,
                                      timeout, host)
    try:
        doc = json.loads(data.decode("utf-8"))
    except Exception:
        doc = {"_raw": data.decode("utf-8", "replace")[:1000]}
    return status, hdrs, doc


class HttpCookie:
    def __init__(self):
        self.cookie = None

    def headers(self, extra=None):
        h = dict(extra or {})
        if self.cookie:
            h["Cookie"] = self.cookie
        return h

    def absorb(self, hdrs):
        for k, v in hdrs.items():
            if k.lower() == "set-cookie":
                self.cookie = v.split(";", 1)[0]


class Lab:
    def __init__(self, release_root, work, stock_config_dir,
                 start_django=False, start_nginx=False, skip_builder=False,
                 timeout=180, primary_dictionary=None, host_dictionary=None):
        self.release_root = Path(release_root).resolve()
        self.work = Path(work)
        self.stock_config_dir = Path(stock_config_dir)
        self.start_django = start_django
        self.start_nginx = start_nginx
        self.skip_builder = skip_builder
        self.timeout = timeout
        self.primary_dictionary = primary_dictionary
        self.host_dictionary = host_dictionary
        self.start_health = False
        self.health_state = self.work / "health.json"
        self.procs = {}
        self.logs = {}
        self.summary = {}

    def env(self, rt, paths, extra=None):
        env = {
            "PATH": ("/usr/share/gcc-arm-none-eabi/bin:/usr/share/avr-gcc/bin:"
                     "/usr/sbin:/usr/bin:/sbin:/bin:"
                     "%s/python/bin:%s/builder/bin" % (rt, rt)),
            "HOME": str(self.work / "home"),
            "TMPDIR": str(self.work / "tmp"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
            "LD_LIBRARY_PATH": "%s/lib:/lib:/usr/lib" % rt,
            "PYTHONPATH": os.pathsep.join(
                [str(rt / p) for p in ["site/guard"] + list(paths)]),
        }
        if extra:
            env.update(extra)
        return env

    def launch(self, name, cmd, cwd, env):
        log = self.work / "logs" / name
        fh = open(str(log), "ab")
        self.logs[name] = log
        proc = subprocess.Popen(cmd, cwd=str(cwd), env=env,
                                stdin=subprocess.DEVNULL, stdout=fh,
                                stderr=subprocess.STDOUT)
        self.procs[name] = proc
        return proc

    def check_procs(self):
        for name, proc in self.procs.items():
            if proc.poll() is not None:
                raise RuntimeError("%s exited %s\n%s" %
                                   (name, proc.returncode, read_tail(self.logs[name], 1500)))

    def wait(self, desc, fn, timeout=None):
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        last = None
        while time.monotonic() < deadline:
            self.check_procs()
            try:
                value = fn()
                if value:
                    return value
            except Exception as e:
                last = e
            time.sleep(0.5)
        self.check_procs()
        raise TimeoutError("%s timed out: %r\n%s" %
                           (desc, last, "\n".join(
                               "%s:\n%s" % (k, read_tail(v, 1200))
                               for k, v in self.logs.items())))

    def had_socket(self, path):
        return os.path.exists(path)

    def setup_work(self):
        if self.work.exists():
            shutil.rmtree(self.work)
        for name in ("config", "gcodes", "logs", "comms", "home", "tmp",
                     "export", "klipper_out", "workspaces", "build_logs"):
            (self.work / name).mkdir(parents=True, exist_ok=True)
        (self.work / "home/gcode_files").mkdir(parents=True, exist_ok=True)
        udisk = Path("/mnt/UDISK")
        prod_config = udisk / "printer_config"
        for d in ("printer_config", "printer_config2", "printer_config3",
                  "printer_config4", "printer_logs", "printer_logs2",
                  "printer_logs3", "printer_logs4"):
            (udisk / d).mkdir(parents=True, exist_ok=True)
        for d in ("upload", "video", "snapshot"):
            (udisk / ".crealityprint" / d).mkdir(parents=True, exist_ok=True)
        # Simulate the stock UI selecting the Ender-3 S1 Plus profile.
        for p in sorted(self.stock_config_dir.iterdir()):
            if p.is_file():
                shutil.copy2(p, prod_config / p.name)
        for p in sorted((self.stock_config_dir / "config").iterdir()):
            if p.is_file():
                shutil.copy2(p, prod_config / p.name)
        shutil.copy2(prod_config / "printer-Ender3s1plus-401.cfg",
                     prod_config / "printer.cfg")
        if not Path("/root/gcode_files").exists():
            os.symlink("/mnt/UDISK/.crealityprint/upload", "/root/gcode_files")
        self.cfg = prod_config / "printer.cfg"
        self.moon_cfg = prod_config / "moonraker.conf"

    def start_runtime(self):
        rt = self.release_root
        self.rt = rt
        self.setup_work()
        for sock in ("/tmp/klippy_uds",):
            try:
                os.unlink(sock)
            except FileNotFoundError:
                pass
        py = rt / "python/bin/python3.12"
        primary_dict = Path(self.primary_dictionary) if self.primary_dictionary else rt / "dict/klipper.dict"
        host_dict = Path(self.host_dictionary) if self.host_dictionary else rt / "dict/klipper.dict"
        self.launch("klippy",
                    [str(py), str(rt / "klipper/klippy/klippy.py"), str(self.cfg),
                     "-d", str(primary_dict),
                     "-d", "rpi=" + str(host_dict),
                     "-o", str(self.work / "debug.out"),
                     "-a", "/tmp/klippy_uds",
                     "-l", str(self.work / "logs/klippy.log")],
                    rt / "klipper",
                    self.env(rt, ["site/klipper", "site/python-can"],
                             extra={"HOME": "/root"}))
        self.wait("klippy socket", lambda: os.path.exists("/tmp/klippy_uds"), 90)
        self.launch("moon",
                    [str(py), str(rt / "moonraker/moonraker/moonraker.py"),
                     "-d", "/mnt/UDISK", "-c", str(self.moon_cfg),
                     "-l", "/mnt/UDISK/printer_logs/moonraker.log"],
                    rt / "moonraker/moonraker",
                    self.env(rt, ["site/moonraker", "moonraker"],
                             extra={"HOME": "/root"}))
        self.wait("moonraker /server/info",
                  lambda: json_request("GET", 7125, "/server/info")[2].get("result"),
                  150)
        self.wait("klipper ready",
                  lambda: (
                      json_request("GET", 7125, "/server/info")[2].get("result", {}).get("klippy_state") == "ready" and
                      json_request("GET", 7125, "/printer/info")[2].get("result", {}).get("state") == "ready"
                  ),
                  240)
        if not self.skip_builder:
            builder_env = self.env(
                rt, ["builder"],
                extra={
                    "MCU_BUILDER_SOURCE_ARCHIVE": str(rt / "builder/mcu_builder/sources/klipper-v0.14.0.tar.gz"),
                    "MCU_BUILDER_WORKSPACE_ROOT": str(self.work / "workspaces"),
                    "MCU_BUILDER_OUTPUT_ROOT": str(self.work / "klipper_out"),
                    "MCU_BUILDER_LOGS_ROOT": str(self.work / "build_logs"),
                    "MCU_BUILDER_EXPORT_ROOT": str(self.work / "export"),
                    "MCU_BUILDER_TOOLCHAIN_PATH": str(rt / "builder/bin"),
                    "MCU_BUILDER_JOBS": "4",
                    "MCU_BUILDER_MAX_CONCURRENT": "1",
                    "MCU_BUILDER_TIMEOUT_SECONDS": "900",
                })
            self.launch("builder",
                        [str(py), "-m", "mcu_builder.service", "--port", "8070"],
                        rt / "builder", builder_env)
            self.launch("proxy",
                        [str(py), "-m", "mcu_builder.routing_proxy",
                         "--port", "8005", "--upstream", "http://127.0.0.1:8004",
                         "--local-origin", "http://127.0.0.1", "--local-port", "80",
                         "--dynamic-origin"],
                        rt / "builder", builder_env)
            self.wait("builder /health",
                      lambda: json_request("GET", 8070, "/health")[2].get("status") == "ok",
                      60)
        if self.start_django:
            self.launch("django",
                        ["/usr/share/creality-env/bin/python", "manage.py",
                         "runserver", "0.0.0.0:8004", "--noreload"],
                        "/usr/share/klipper-brain/CrealityPrint",
                        {"PATH": "/usr/share/creality-env/bin:/usr/bin:/bin",
                         "HOME": "/root"})
            self.wait("vendor Django",
                      lambda: json_request("GET", 8004,
                                           "/settings/machine_info/?method=get_server_url")[0] == 200,
                      180)
        if self.start_nginx:
            self.launch("nginx",
                        ["/usr/sbin/nginx", "-c", "/etc/nginx/nginx.conf",
                         "-g", "daemon off;"],
                        "/", {"PATH": "/usr/sbin:/usr/bin:/bin", "HOME": "/root"})
            self.wait("nginx port 8000",
                      lambda: http_request("GET", 8000, "/")[0] == 200, 30)
        if self.start_health:
            self.run_health()

    def run_health(self):
        trial = Path("/mnt/UDISK/sonicpad/.phase3-trial")
        trial_present = trial.is_file()
        self.launch("health",
                    ["/usr/bin/python3.7", "/usr/lib/sonicpad/health_supervisor.py",
                     "--root", "/mnt/UDISK/sonicpad", "--interval", "1",
                     "--trial-samples", "3", "--trial-timeout", "30",
                     "--state-file", str(self.health_state)],
                    "/", {"PATH": "/usr/bin:/bin", "HOME": "/root"})
        def health_ready():
            if not self.health_state.is_file():
                return False
            state = json.loads(self.health_state.read_text())
            if trial_present:
                return (not trial.exists() and state.get("trial_result") in
                        ("committed", "rolled back"))
            return state.get("sample_count", 0) >= 3
        self.wait("health trial/monitor", health_ready, 60)
        state = json.loads(self.health_state.read_text())
        self.summary["health"] = state
        self.summary["health"]["trial_was_present"] = trial_present

    def probe_runtime(self):
        info = json_request("GET", 7125, "/server/info")[2].get("result", {})
        pinfo = json_request("GET", 7125, "/printer/info")[2].get("result", {})
        objects = json_request("GET", 7125, "/printer/objects/list")[2].get("result", {}).get("objects", [])
        status, hdrs, _ = http_request(
            "OPTIONS", 7125, "/server/info",
            headers={
                "Origin": "http://127.0.0.1:8000",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "CXSW-OS-LANG",
            })
        allow_headers = ""
        for k, v in hdrs.items():
            if k.lower() == "access-control-allow-headers":
                allow_headers = v
        self.summary["runtime"] = {
            "moonraker_version": info.get("moonraker_version"),
            "klippy_connected": info.get("klippy_connected"),
            "klippy_state": info.get("klippy_state"),
            "software_version": pinfo.get("software_version"),
            "config_file": pinfo.get("config_file"),
            "modules_present": sorted(MODULES & set(objects)),
            "modules_expected": sorted(MODULES),
            "cors_status": status,
            "cors_allow_headers": allow_headers,
            "cors_custom_header_allowed": "CXSW-OS-LANG" in allow_headers,
        }
        self.summary["runtime"]["ok"] = (
            info.get("moonraker_version") == EXPECTED_MOONRAKER and
            info.get("klippy_connected") is True and
            info.get("klippy_state") == "ready" and
            pinfo.get("software_version") == EXPECTED_KLIPPER and
            MODULES.issubset(set(objects)) and
            "CXSW-OS-LANG" in allow_headers)

    def proxy_get_server_url(self, host_header="127.0.0.1"):
        url = "/settings/machine_info/?method=get_server_url"
        direct = json_request("GET", 8004, url)[2]
        status, hdrs, proxied = json_request(
            "GET", 80, url, headers={"Host": host_header})
        self.summary["proxy"] = {
            "direct_data": direct.get("data"),
            "proxied_status": status,
            "proxied_data": proxied.get("data"),
            "host_header": host_header,
        }
        data = proxied.get("data") or {}
        self.summary["proxy"]["ok"] = (
            status == 200 and
            data.get("klipper_complie_url") == "http://" + host_header and
            data.get("klipper_complie_port") == 80 and
            data.get("mcu_builder_routing") == "same-origin-local-builder")

    def static_ui(self):
        status, hdrs, body = http_request("GET", 8000, "/")
        self.summary["ui"] = {
            "port_8000_status": status,
            "bytes": len(body),
            "has_fluidd": b"fluidd" in body.lower() or b"app." in body.lower(),
        }

    def builder_http(self, path, method, body, cookie, timeout=1200):
        headers = cookie.headers()
        status, hdrs, doc = json_request("POST", 80, path, body, headers,
                                         timeout=timeout, host=HOST)
        cookie.absorb(hdrs)
        return status, doc

    def builder_export(self, cookie, url):
        body = {"method": "copy_printer_binary_to_disk",
                "params": {"url": url, "u_path": "/mnt/exUDISK/phase3c"}}
        status, hdrs, doc = json_request("POST", 80, "/settings/printer/bin/",
                                         body, cookie.headers(), timeout=60)
        cookie.absorb(hdrs)
        return status, doc

    def builder_build(self, label, path, body, cookie, timeout=1200):
        status, doc = self.builder_http(path, "POST", body, cookie, timeout)
        result = {"status": status, "response": doc}
        if path.startswith("/settings/printer/bin"):
            build_id = (doc.get("data") or {}).get("build_id")
            result["build_id"] = build_id
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                self.check_procs()
                st, _, poll = json_request(
                    "GET", 80,
                    "/settings/printer/bin/?method=get_complie_klipper_result",
                    headers=cookie.headers(), timeout=30)
                data = poll.get("data") or {}
                if data.get("status") == "success":
                    result["result"] = data
                    result["ok"] = True
                    break
                if data.get("status") == "failed":
                    result["result"] = data
                    result["ok"] = False
                    break
                time.sleep(1.0)
            else:
                result["ok"] = False
                result["error"] = "poll timeout"
        else:
            data = doc.get("data") or {}
            result["ok"] = status == 200 and doc.get("code") == "0000" and bool(doc.get("config_url"))
            result["config_url"] = doc.get("config_url")
            result["data"] = data
        if result.get("ok"):
            url = (result.get("result") or {}).get("config_url") or result.get("config_url")
            result["config_url"] = url
            if url:
                p = Path(url)
                result["output_exists"] = p.is_file()
                if p.is_file():
                    result["output_bytes"] = p.stat().st_size
                    result["output_sha256"] = sha256_file(p)
            estatus, edoc = self.builder_export(cookie, url)
            result["export_status"] = estatus
            result["export_response"] = edoc
            exp = (edoc.get("data") or "")
            if estatus == 200 and edoc.get("code") == "0000" and exp:
                result["export_path"] = exp
                result["export_exists"] = Path(exp).is_file()
                if Path(exp).is_file():
                    result["export_sha256"] = sha256_file(exp)
                    result["export_hash_matches"] = (result["export_sha256"] ==
                                                     result.get("output_sha256"))
        self.summary[label] = result

    def run_builder_tests(self):
        if self.skip_builder:
            return
        base = Path("/opt/phase3-repo/revival/tests/phase2b/configs")
        stm32 = (base / "stm32f401-64k-usart1.config").read_text()
        avr = (base / "avr-ui-atmega2560.config").read_text()
        cookie = HttpCookie()
        self.builder_build("builder_stm32_async", "/settings/printer/bin/?method=async_complie_klipper",
                           {"params": {"config_text": stm32, "dn": "PHASE3C-STM32"}},
                           cookie)
        cookie2 = HttpCookie()
        self.builder_build("builder_avr_sync", "/api/feedback/update_klipper_bin/",
                           {"config_text": avr, "dn": "PHASE3C-AVR"}, cookie2)

    def stop(self):
        for name in ("health", "nginx", "django", "proxy", "builder", "moon", "klippy"):
            proc = self.procs.get(name)
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        try:
            os.unlink("/tmp/klippy_uds")
        except FileNotFoundError:
            pass

    def close(self):
        self.stop()

    def report(self):
        result = {"schema": "sonicpad-phase3c-lab/1",
                  "work": str(self.work),
                  "release": str(self.release_root),
                  "result": self.summary}
        result["logs"] = {k: str(v) for k, v in self.logs.items()}
        return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--release", default="/mnt/UDISK/sonicpad/current")
    ap.add_argument("--work", default="/tmp/phase3-lab")
    ap.add_argument("--stock-config-dir", default="/usr/share/klipper-brain/printer_config")
    ap.add_argument("--start-django", action="store_true")
    ap.add_argument("--start-nginx", action="store_true")
    ap.add_argument("--builder-tests", action="store_true")
    ap.add_argument("--health", action="store_true")
    ap.add_argument("--skip-builder", action="store_true")
    ap.add_argument("--timeout", type=float, default=180)
    ap.add_argument("--primary-dictionary")
    ap.add_argument("--host-dictionary")
    ap.add_argument("--result")
    args = ap.parse_args(argv)
    lab = Lab(args.release, args.work, args.stock_config_dir,
              start_django=args.start_django, start_nginx=args.start_nginx,
              skip_builder=args.skip_builder, timeout=args.timeout,
              primary_dictionary=args.primary_dictionary,
              host_dictionary=args.host_dictionary)
    lab.start_health = args.health
    ok = False
    try:
        lab.start_runtime()
        lab.probe_runtime()
        if args.start_django and args.start_nginx:
            lab.proxy_get_server_url()
            lab.static_ui()
        if args.builder_tests:
            lab.run_builder_tests()
        ok = bool(lab.summary.get("runtime", {}).get("ok"))
        if args.start_django and args.start_nginx:
            ok = ok and bool(lab.summary.get("proxy", {}).get("ok"))
        if args.builder_tests:
            ok = ok and bool(lab.summary.get("builder_stm32_async", {}).get("ok")) \
                    and bool(lab.summary.get("builder_avr_sync", {}).get("ok"))
    except Exception as e:
        lab.summary["error"] = "%s: %s" % (type(e).__name__, e)
        ok = False
    finally:
        lab.stop()
        result = lab.report()
        result["ok"] = ok
        if args.result:
            Path(args.result).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                                         encoding="utf-8")
        print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
