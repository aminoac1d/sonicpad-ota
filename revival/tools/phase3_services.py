"""Offline smoke test for trusted staged releases. Linux workstation only."""
import argparse
from contextlib import ExitStack
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time

import phase3_release as release

HOST = "127.0.0.1"
MODULES = {"pause_resume", "display_status", "virtual_sdcard"}


class VendorFixture(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"data":{"klipper_complie_url":"fixture","klipper_complie_port":1,"keep":42}}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def owns_listener(pid, port):
    sockets = set()
    for fd in Path(f"/proc/{pid}/fd").iterdir():
        try:
            sockets.add(os.readlink(fd))
        except FileNotFoundError:
            continue
    binds = []
    for table in ("tcp", "tcp6"):
        path = Path("/proc/net") / table
        if not path.exists():
            continue
        for line in path.read_text().splitlines()[1:]:
            row = line.split()
            if row[3] == "0A" and f"socket:[{row[9]}]" in sockets:
                binds.append(row[1])
    return binds == [f"0100007F:{port:04X}"]


def get(proc, port, path):
    if proc.poll() is not None or not owns_listener(proc.pid, port):
        raise ConnectionError("candidate listener unavailable")
    conn = HTTPConnection(HOST, port, timeout=1)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        if resp.status != 200:
            raise ConnectionError(f"{path} HTTP {resp.status}")
        return json.loads(resp.read(262144))
    finally:
        conn.close()


def ready(children, ports, cfg, commit):
    def fetch(name, path):
        return get(children[name], ports[name], path)

    builder = fetch("builder", "/health")
    routed = fetch("proxy", "/?method=get_server_url")["data"]
    plain = fetch("proxy", "/?method=get_machine_info")["data"]
    server = fetch("moon", "/server/info")["result"]
    printer = fetch("moon", "/printer/info")["result"]
    objects = fetch("moon", "/printer/objects/list")["result"]["objects"]
    return (builder["status"] == "ok" and builder["service"] == "sonicpad-mcu-builder"
            and builder["source_commit"] == commit and "STM32F401" in builder["profiles"]
            and routed == dict(plain, klipper_complie_url="http://127.0.0.1",
                               klipper_complie_port=8000, mcu_builder_routing="same-origin-local-builder")
            and plain == dict(klipper_complie_url="fixture", klipper_complie_port=1, keep=42)
            and server["klippy_connected"] is True and server["klippy_state"] == "ready"
            and printer["state"] == "ready" and printer["config_file"] == str(cfg)
            and MODULES.issubset(objects) and all(p.poll() is None for p in children.values()))


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def configs(work, port):
    for name in ("config", "gcodes", "logs", "comms", "home", "tmp", "export"):
        (work / name).mkdir()
    cfg = work / "config/printer.cfg"
    cfg.write_text(f"""[mcu]
serial: {work}/absent
[printer]
kinematics: none
max_velocity: 300
max_accel: 3000
[display_status]
[pause_resume]
[virtual_sdcard]
path: {work}/gcodes
""")
    (work / "config/moonraker.conf").write_text(f"""[server]
host: 127.0.0.1
port: {port}
klippy_uds_address: {work}/comms/klippy.sock
[authorization]
trusted_clients:
  127.0.0.1
[file_manager]
[machine]
provider: none
""")
    return cfg


def smoke(rt, timeout=120, interval=1):
    """Run only the candidate's simulator and lab HTTP services, then stop them."""
    commit = json.loads((rt / "builder/mcu_builder/source.json").read_text())["commit"]
    with ExitStack() as stack:
        work = Path(stack.enter_context(tempfile.TemporaryDirectory(dir="/tmp")))
        fixture = stack.enter_context(HTTPServer((HOST, 0), VendorFixture))
        thread = threading.Thread(target=fixture.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        stack.callback(thread.join)
        stack.callback(fixture.shutdown)
        ports = {}
        with ExitStack() as reservations:
            for name in ("moon", "builder", "proxy"):
                sock = reservations.enter_context(socket.socket())
                sock.bind((HOST, 0))
                ports[name] = sock.getsockname()[1]
        cfg = configs(work, ports["moon"])
        children = {}
        deadline = time.monotonic() + timeout

        def launch(name, cwd, paths, *args):
            log = stack.enter_context((work / "logs" / name).open("wb"))
            env = dict(PATH=f"{rt}/python/bin:/usr/bin:/bin", HOME=str(work / "home"),
                       TMPDIR=str(work / "tmp"), PYTHONDONTWRITEBYTECODE="1",
                       PYTHONNOUSERSITE="1", LD_LIBRARY_PATH=f"{rt}/lib:/lib:/usr/lib",
                       PYTHONPATH=os.pathsep.join(str(rt / p) for p in ["site/guard", *paths]))
            if name == "builder":
                for key in ("workspace", "output", "logs", "export"):
                    env["MCU_BUILDER_" + key.upper() + "_ROOT"] = str(work / key)
                env["MCU_BUILDER_SOURCE_ARCHIVE"] = str(rt / release.location(release.SOURCE))
                env["MCU_BUILDER_TOOLCHAIN_PATH"] = str(rt / "builder/bin")
            proc = subprocess.Popen([rt / release.RUNTIME[0], *args], env=env, cwd=rt / cwd,
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
            stack.callback(stop, proc)
            children[name] = proc

        def check():
            for name, proc in children.items():
                if proc.poll() is not None:
                    tail = (work / "logs" / name).read_text(errors="replace")[-512:]
                    raise RuntimeError(f"{name} exited {proc.returncode} {tail}")
            if time.monotonic() >= deadline:
                raise TimeoutError("candidate readiness timeout")

        uds = work / "comms/klippy.sock"
        launch("klippy", "klipper", ["site/klipper", "site/python-can"],
               rt / release.RUNTIME[1], cfg, "-d", rt / "dict/klipper.dict",
               "-o", work / "debug.out", "-a", uds, "-I", work / "input",
               "-l", work / "logs/klippy.log")
        while not uds.is_socket():
            check()
            time.sleep(.05)
        launch("moon", "moonraker/moonraker", ["site/moonraker", "moonraker"],
               rt / release.RUNTIME[2], "-d", work, "-c", work / "config/moonraker.conf",
               "-l", work / "logs/moonraker.log")
        launch("builder", "builder", ["builder"], "-m", "mcu_builder.service",
               "--port", str(ports["builder"]))
        launch("proxy", "builder", ["builder"], "-m", "mcu_builder.routing_proxy",
               "--port", str(ports["proxy"]), "--upstream", f"http://{HOST}:{fixture.server_port}")
        count = 0
        while count < 3:
            check()
            try:
                count = count + 1 if ready(children, ports, cfg, commit) else 0
            except (OSError, HTTPException, ValueError, KeyError):
                count = 0
            check()
            if count < 3:
                time.sleep(interval)
        return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("version")
    args = parser.parse_args()
    with release.locked(args.lab) as root:
        release.require(not os.path.lexists(root / ".phase3-pending"), "recover first")
        candidate = release.verify(root, args.version)
        manifest = json.loads((candidate / ".phase3.json").read_text())
        release.require(manifest["pins"] == release.pins(), "unexpected release pins")
        smoke(candidate)
        release.verify(root, args.version)
    print("PASS 3 consecutive samples, services stopped, pointers unchanged")
