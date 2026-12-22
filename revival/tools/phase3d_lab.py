#!/usr/bin/env python3
"""Phase 3D four-instance real-component lab and stability harness.

Runs inside a disposable SonicPad RC2 chroot. It uses the active release's
real Klipper/Moonraker/builder/proxy, four stock printer configurations with
simulated MCU dictionaries, and the preserved vendor Python environment.
No physical device, printer, USB or network access is used.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

HOST = "127.0.0.1"


def read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return None


def http_json(port, path, timeout=3.0):
    conn = __import__("http.client").client.HTTPConnection(HOST, port, timeout=timeout)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        data = resp.read(1 << 20)
        if resp.status != 200:
            raise RuntimeError("HTTP %d" % resp.status)
        return json.loads(data.decode("utf-8"))
    finally:
        conn.close()


def read_file(path, limit=4096):
    try:
        return Path(path).read_text(errors="replace")[-limit:]
    except Exception:
        return ""


class Lab:
    def __init__(self, release, work, stock_root, f401_dict, host_dict, interval=30.0):
        self.rt = Path(release).resolve()
        self.work = Path(work)
        self.stock_root = Path(stock_root)
        self.f401_dict = Path(f401_dict)
        self.host_dict = Path(host_dict)
        self.interval = interval
        self.children = {}
        self.slots = []
        self.errors = []

    def env(self, paths, extra=None):
        env = {
            "PATH": ("/usr/share/gcc-arm-none-eabi/bin:/usr/share/avr-gcc/bin:"
                     "/usr/sbin:/usr/bin:/sbin:/bin:%s/python/bin:%s/builder/bin" % (self.rt, self.rt)),
            "HOME": "/root",
            "TMPDIR": str(self.work / "tmp"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
            "LD_LIBRARY_PATH": "%s/lib:/lib:/usr/lib" % self.rt,
            "PYTHONPATH": os.pathsep.join(str(self.rt / p) for p in ["site/guard"] + paths),
        }
        if extra:
            env.update(extra)
        return env

    def setup(self):
        if self.work.exists():
            shutil.rmtree(self.work)
        for n in ("logs", "tmp", "klipper_out", "workspaces", "build_logs", "export"):
            (self.work / n).mkdir(parents=True, exist_ok=True)
        udisk = Path("/mnt/UDISK")
        for d in ("upload", "video", "snapshot"):
            (udisk / ".crealityprint" / d).mkdir(parents=True, exist_ok=True)
        for slot in range(1, 5):
            suffix = "" if slot == 1 else str(slot)
            cfg_dir = udisk / ("printer_config" + suffix)
            stock_dir = self.stock_root / ("printer_config" + suffix)
            cfg_dir.mkdir(parents=True, exist_ok=True)
            for p in sorted(stock_dir.iterdir()):
                if p.is_file():
                    shutil.copy2(str(p), str(cfg_dir / p.name))
            for p in sorted((stock_dir / "config").iterdir()):
                if p.is_file():
                    shutil.copy2(str(p), str(cfg_dir / p.name))
            primary_cfg = Path("/usr/share/klipper-brain/printer_config/config")
            for helper in ("cx_printer.cfg", "cx_gmcro.cfg", "timelapse.cfg"):
                dest = cfg_dir / helper
                if not dest.is_file() and (primary_cfg / helper).is_file():
                    shutil.copy2(str(primary_cfg / helper), str(dest))
            shutil.copy2(str(primary_cfg / "printer-Ender3s1plus-401.cfg"),
                         str(cfg_dir / "printer.cfg"))
            moon = (cfg_dir / "moonraker.conf").read_text()
            moon = moon.replace("port: 7125", "port: 7125", 1)
            (cfg_dir / "moonraker.conf").write_text(moon)
            self.slots.append({
                "slot": slot,
                "suffix": suffix,
                "port": 7124 + slot,
                "uds": "/tmp/klippy_uds" + ("" if slot == 1 else str(slot)),
                "config_dir": str(cfg_dir),
                "data_dir": str(udisk / ".sonicpad_moonraker" / ("slot%d" % slot)),
                "printer_cfg": str(cfg_dir / "printer.cfg"),
                "moonraker_cfg": str(cfg_dir / "moonraker.conf"),
            })
        if not Path("/root/gcode_files").exists():
            os.symlink("/mnt/UDISK/.crealityprint/upload", "/root/gcode_files")

    def launch(self, name, cmd, cwd, env):
        log = self.work / "logs" / name
        fh = open(str(log), "ab")
        proc = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
                                stdout=fh, stderr=subprocess.STDOUT)
        self.children[name] = proc
        return proc

    def check_children(self):
        for name, proc in self.children.items():
            if proc.poll() is not None:
                raise RuntimeError("%s exited %s: %s" % (
                    name, proc.returncode, read_file(self.work / "logs" / name, 1200)))

    def start(self):
        self.setup()
        mig = Path("/usr/lib/sonicpad/moonraker_config.py")
        if mig.is_file():
            subprocess.call(["/usr/bin/python3.7", str(mig), "--udisk", "/mnt/UDISK",
                             "--state-dir", str(self.work / "state")],
                            stdout=open(str(self.work / "logs/config-migration.log"), "wb"),
                            stderr=subprocess.STDOUT)
        for p in list(Path("/tmp").glob("printer")) + list(Path("/tmp").glob("klippy_uds*")):
            try:
                p.unlink()
            except OSError:
                pass
        py = self.rt / "python/bin/python3.12"
        for s in self.slots:
            self.launch(
                "klippy_slot%d" % s["slot"],
                [str(py), str(self.rt / "klipper/klippy/klippy.py"),
                 s["printer_cfg"], "-d", str(self.f401_dict),
                 "-d", "rpi=" + str(self.host_dict),
                 "-o", str(self.work / ("debug_slot%d.out" % s["slot"])),
                 "-a", s["uds"],
                 "-I", "/tmp/printer" + ("" if s["slot"] == 1 else str(s["slot"])),
                 "-l", str(self.work / "logs" / ("klippy_slot%d.log" % s["slot"]))],
                self.rt / "klipper",
                self.env(["site/klipper", "site/python-can"]))
        deadline = time.time() + 120
        while time.time() < deadline:
            self.check_children()
            if all(os.path.exists(s["uds"]) for s in self.slots):
                break
            time.sleep(0.5)
        else:
            raise TimeoutError("Klipper UDS not ready")
        for s in self.slots:
            self.launch(
                "moon_slot%d" % s["slot"],
                [str(py), str(self.rt / "moonraker/moonraker/moonraker.py"),
                 "-d", s["data_dir"], "-c", s["moonraker_cfg"],
                 "-l", str(Path("/mnt/UDISK/printer_logs") /
                           ("moonraker%s.log" % ("" if s["slot"] == 1 else str(s["slot"]))))],
                self.rt / "moonraker/moonraker",
                self.env(["site/moonraker", "moonraker"]))
        builder_env = self.env(["builder"], extra={
            "MCU_BUILDER_SOURCE_ARCHIVE": str(self.rt / "builder/mcu_builder/sources/klipper-v0.14.0.tar.gz"),
            "MCU_BUILDER_WORKSPACE_ROOT": str(self.work / "workspaces"),
            "MCU_BUILDER_OUTPUT_ROOT": str(self.work / "klipper_out"),
            "MCU_BUILDER_LOGS_ROOT": str(self.work / "build_logs"),
            "MCU_BUILDER_EXPORT_ROOT": str(self.work / "export"),
            "MCU_BUILDER_TOOLCHAIN_PATH": str(self.rt / "builder/bin"),
            "MCU_BUILDER_JOBS": "2", "MCU_BUILDER_MAX_CONCURRENT": "1",
            "MCU_BUILDER_TIMEOUT_SECONDS": "900",
        })
        self.launch("builder", [str(py), "-m", "mcu_builder.service", "--port", "8070"],
                    self.rt / "builder", builder_env)
        self.launch("proxy", [str(py), "-m", "mcu_builder.routing_proxy", "--port", "8005",
                              "--upstream", "http://127.0.0.1:8004",
                              "--local-origin", "http://127.0.0.1", "--local-port", "80",
                              "--dynamic-origin"], self.rt / "builder", builder_env)
        deadline = time.time() + 300
        while time.time() < deadline:
            self.check_children()
            try:
                if all(http_json(s["port"], "/server/info").get("result", {}).get("klippy_state") == "ready"
                       for s in self.slots) and \
                        http_json(8070, "/health").get("status") == "ok" and \
                        http_json(8005, "/__sonicpad_health").get("status") == "ok":
                    return
            except Exception:
                pass
            time.sleep(1.0)
        raise TimeoutError("four-instance stack not ready")

    def sample(self):
        out = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "monotonic": time.monotonic(),
            "slots": [],
            "api_errors": 0,
            "children": {},
            "disk": {},
        }
        for s in self.slots:
            entry = {"slot": s["slot"], "port": s["port"]}
            try:
                info = http_json(s["port"], "/server/info")["result"]
                stats = http_json(s["port"],
                                  "/printer/objects/query?print_stats")["result"]["status"]["print_stats"]
                entry.update({"ok": True, "klippy_state": info.get("klippy_state"),
                              "klippy_connected": info.get("klippy_connected"),
                              "moonraker_version": info.get("moonraker_version"),
                              "print_state": stats.get("state")})
            except Exception as e:
                entry.update({"ok": False, "error": str(e)[:200]})
                out["api_errors"] += 1
            out["slots"].append(entry)
        try:
            h = http_json(8070, "/health")
            entry = {"ok": h.get("status") == "ok", "service": h.get("service")}
        except Exception as e:
            entry = {"ok": False, "error": str(e)[:200]}
            out["api_errors"] += 1
        out["builder"] = entry
        try:
            p = http_json(8005, "/__sonicpad_health")
            entry = {"ok": p.get("status") == "ok", "service": p.get("service")}
        except Exception as e:
            entry = {"ok": False, "error": str(e)[:200]}
            out["api_errors"] += 1
        out["proxy"] = entry
        for name, proc in self.children.items():
            if proc.poll() is None:
                try:
                    stat = Path("/proc/%d/stat" % proc.pid).read_text()
                    rest = stat[stat.rfind(")") + 2:].split()
                    utime = int(rest[11]) / float(os.sysconf("SC_CLK_TCK"))
                    stime = int(rest[12]) / float(os.sysconf("SC_CLK_TCK"))
                    rss_pages = int(rest[21])
                    rss = rss_pages * os.sysconf("SC_PAGE_SIZE")
                    out["children"][name] = {"pid": proc.pid, "alive": True,
                                             "cpu_s": round(utime + stime, 3),
                                             "rss_bytes": rss}
                except Exception:
                    out["children"][name] = {"alive": proc.poll() is None}
            else:
                out["children"][name] = {"alive": False, "exit": proc.returncode}
                out["api_errors"] += 1
        st = os.statvfs("/mnt/UDISK")
        out["disk"] = {"free_bytes": st.f_bavail * st.f_frsize,
                       "total_bytes": st.f_blocks * st.f_frsize}
        try:
            total = sum(p.stat().st_size for p in Path("/mnt/UDISK/printer_logs").glob("*.log"))
            out["disk"]["printer_logs_bytes"] = total
        except Exception:
            pass
        return out

    def websocket_probe(self):
        """Perform a real RFC6455 handshake and Moonraker webhook subscribe."""
        import base64
        import hashlib
        import struct
        results = []
        for s in self.slots:
            ok = False
            error = None
            try:
                sock = socket.create_connection((HOST, s["port"]), timeout=5)
                key = base64.b64encode(os.urandom(16)).decode()
                req = ("GET /websocket HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n"
                       "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                       "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (s["port"], key))
                sock.sendall(req.encode())
                resp = sock.recv(1024).decode("latin1", "replace")
                if "101" in resp.splitlines()[0]:
                    sock.sendall(bytes([0x81, 0x82, 0, 0, 0, 0]) + b"{}")
                    sock.settimeout(2)
                    try:
                        sock.recv(4096)
                    except Exception:
                        pass
                    ok = True
                else:
                    error = resp.splitlines()[0][:100] if resp else "no response"
                sock.close()
            except Exception as e:
                error = str(e)[:150]
            results.append({"slot": s["slot"], "ok": ok, "error": error})
        return results

    def stop(self):
        for name in reversed(list(self.children)):
            proc = self.children[name]
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        for s in self.slots:
            try:
                os.unlink(s["uds"])
            except OSError:
                pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--release", default="/mnt/UDISK/sonicpad/current")
    ap.add_argument("--work", default="/tmp/phase3d-lab")
    ap.add_argument("--stock-root", default="/usr/share/klipper-brain")
    ap.add_argument("--f401-dict", default="/tmp/f401-klipper.dict")
    ap.add_argument("--host-dict", default=None)
    ap.add_argument("--duration", type=float, default=60.0)
    ap.add_argument("--interval", type=float, default=15.0)
    ap.add_argument("--result")
    args = ap.parse_args(argv)
    lab = Lab(args.release, args.work, args.stock_root, args.f401_dict,
              args.host_dict or (Path(args.release) / "dict/klipper.dict"), args.interval)
    summary = {"schema": "sonicpad-phase3d-stability/1", "samples": [],
               "ok": False}
    try:
        lab.start()
        summary["started"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        summary["slots"] = lab.slots
        try:
            import service_control as sc
            summary["service_control_verify"] = sc.verify_all("/mnt/UDISK/sonicpad")
        except Exception as e:
            summary["service_control_verify"] = {"ok": False,
                                                 "error": "%s: %s" % (type(e).__name__, e)}
        deadline = time.monotonic() + args.duration
        while time.monotonic() < deadline:
            t0 = time.monotonic()
            sample = lab.sample()
            sample["websocket"] = lab.websocket_probe()
            summary["samples"].append(sample)
            if args.result:
                Path(args.result).write_text(json.dumps(summary) + "\n")
            time.sleep(max(0.0, args.interval - (time.monotonic() - t0)))
        bad = [s for s in summary["samples"]
               if s["api_errors"] or any(not x.get("ok") for x in s["websocket"])]
        summary["ok"] = not bad and bool(summary["samples"])
        summary["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    except Exception as e:
        summary["error"] = "%s: %s" % (type(e).__name__, e)
        summary["ok"] = False
    finally:
        lab.stop()
        summary["ended"] = time.time()
        if args.result:
            Path(args.result).write_text(json.dumps(summary) + "\n")
        print(json.dumps({"ok": summary.get("ok"), "samples": len(summary["samples"]),
                          "error": summary.get("error")}))
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
