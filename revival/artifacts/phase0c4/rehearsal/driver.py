#!/usr/bin/env python3
"""Offline Phase 0C-4 rehearsal driver (runs inside an arm64 test container).

Starts disposable mock stock services, installs the exact corrected scripts,
and executes the specified scenario with the actual C3 runtime bundle through
a BusyBox shell. It never touches a physical SonicPad.
"""
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import time
import urllib.request
from io import BytesIO

BASE = "/opt/rehearsal"
PY = "/opt/runtime/python/bin/python3.12"
BUSY = "/opt/c3-busybox/busybox"
BB_BIN = "/tmp/c3bb/bin"
UDISK = "/mnt/UDISK"
TEST_ROOT = "/mnt/UDISK/.c3-physical-test"
SCRIPTS = "/mnt/UDISK/c3-physical"
RUNNER = SCRIPTS + "/c3_physical_run.sh"
ROLLBACK = SCRIPTS + "/c3_physical_rollback.sh"
UPDATE_CHECK = SCRIPTS + "/c3_physical_update_check.sh"
BUNDLE = SCRIPTS + "/runtime.tar.gz"
ACTUAL_BUNDLE = BASE + "/runtime.tar.gz"
FW_PRINTENV = "/sbin/fw_printenv"
FAKE_FW_ENV = "/tmp/c3-fake-fw-env"
STOCK_PORTS = [7125, 7126, 7127, 7128]
STOCK_UDS = "/tmp/klippy_uds"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def run_capture(cmd, env=None, timeout=600, cwd=None):
    p = subprocess.run(cmd, env=env, cwd=cwd, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, timeout=timeout)
    return p.returncode, p.stdout


def http_ok(port, path="/server/info"):
    try:
        with OPENER.open("http://127.0.0.1:%d%s" % (port, path), timeout=3) as r:
            r.read()
            return r.status == 200
    except Exception:
        return False


def make_busybox_path():
    os.makedirs(BB_BIN, exist_ok=True)
    for applet in ("sh", "ash", "awk", "grep", "sha256sum", "tar", "df", "ps",
                   "dd", "tr", "kill", "sleep", "date", "cat", "mkdir", "rmdir",
                   "rm", "chmod", "id", "head", "tail", "cut", "sort", "uniq",
                   "wc", "find", "readlink", "cp", "mv", "ln", "xargs", "basename",
                   "dirname", "expr", "env", "hostname", "uname", "touch", "mktemp",
                   "nc", "echo", "printf", "test", "true", "false"):
        p = os.path.join(BB_BIN, applet)
        try:
            os.unlink(p)
        except FileNotFoundError:
            pass
        os.symlink(BUSY, p)


def busy_env(extra=None):
    env = os.environ.copy()
    for k in ("C3_TEST_ROOT", "C3_BUNDLE", "C3_BUNDLE_SHA256", "C3_PORT",
              "C3_MIN_MEM_KB", "C3_MIN_DISK_KB", "C3_MIN_MEM_PREFLIGHT_KB",
              "C3_MIN_DISK_PREFLIGHT_KB"):
        env.pop(k, None)
    env["PATH"] = BB_BIN
    if extra:
        env.update(extra)
    return env


def cmdline(pid):
    try:
        return open("/proc/%d/cmdline" % int(pid), "rb").read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except Exception:
        return ""


def starttime(pid):
    try:
        data = open("/proc/%d/stat" % int(pid), "r").read()
        rest = data[data.rfind(")") + 2:].split()
        return rest[19]
    except Exception:
        return None


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def reset_udisk():
    os.makedirs(UDISK, exist_ok=True)
    for name in os.listdir(UDISK):
        p = os.path.join(UDISK, name)
        if os.path.isdir(p) and not os.path.islink(p):
            shutil.rmtree(p)
        else:
            os.unlink(p)


def install_scripts(wrong_hash=False, preexisting_root=False):
    os.makedirs(SCRIPTS, exist_ok=True)
    for name in os.listdir(os.path.join(BASE, "scripts")):
        shutil.copyfile(os.path.join(BASE, "scripts", name),
                        os.path.join(SCRIPTS, name))
    if wrong_hash:
        with open(BUNDLE, "wb") as f:
            f.write(b"not the expected C3 runtime bundle\n")
    else:
        shutil.copyfile(ACTUAL_BUNDLE, BUNDLE)
    if preexisting_root:
        os.makedirs(TEST_ROOT, exist_ok=True)
        with open(os.path.join(TEST_ROOT, "sentinel-preexisting.txt"), "w") as f:
            f.write("preexisting-test-root-sentinel\n")


def install_fake_fw_printenv():
    os.makedirs("/sbin", exist_ok=True)
    with open(FW_PRINTENV, "w") as f:
        f.write("#!/bin/sh\n"
                "if [ -f %s ]; then cat %s; exit 0; fi\n"
                "printf 'boot_partition=bootA\\nswu_version=1.0.6.43.51\\n'\n" %
                (FAKE_FW_ENV, FAKE_FW_ENV))
    os.chmod(FW_PRINTENV, 0o755)
    reset_update_state()


def reset_update_state():
    for p in (FAKE_FW_ENV, "/tmp/upgrade.json", "/tmp/swupdate_param_file"):
        try:
            os.unlink(p)
        except FileNotFoundError:
            pass


def make_sentinels():
    with open(os.path.join(UDISK, "sentinel-outside.txt"), "w") as f:
        f.write("outside-owned-test-root-sentinel\n")
    os.makedirs(os.path.join(UDISK, "pre-existing-dir"), exist_ok=True)
    with open(os.path.join(UDISK, "pre-existing-dir", "keep.txt"), "w") as f:
        f.write("pre-existing-directory-sentinel\n")
    return {
        os.path.join(UDISK, "sentinel-outside.txt"):
            sha256_file(os.path.join(UDISK, "sentinel-outside.txt")),
        os.path.join(UDISK, "pre-existing-dir", "keep.txt"):
            sha256_file(os.path.join(UDISK, "pre-existing-dir", "keep.txt")),
    }


def sentinels_ok(snap):
    out = {}
    for path, digest in snap.items():
        try:
            out[path] = os.path.isfile(path) and sha256_file(path) == digest
        except Exception:
            out[path] = False
    return out


def test_root_processes():
    found = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        cmd = cmdline(int(name))
        if TEST_ROOT in cmd:
            found.append("%s %s" % (name, cmd[:220]))
    return found


def test_root_exists():
    return os.path.exists(TEST_ROOT) or os.path.islink(TEST_ROOT)


class Stock:
    def __init__(self):
        self.procs = []

    def start(self):
        for path in ("/tmp/klippy_uds",):
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
        for port in STOCK_PORTS:
            self.procs.append(("moonraker", port, subprocess.Popen(
                [PY, os.path.join(BASE, "stock_moonraker.py"), "--port", str(port)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
        self.procs.append(("klipper", None, subprocess.Popen(
            [PY, os.path.join(BASE, "stock_klippy.py"), "--uds", "/tmp/klippy_uds"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
        self.procs.append(("mcu", None, subprocess.Popen(
            [PY, os.path.join(BASE, "stock_klipper_mcu.py")],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
        deadline = time.time() + 20
        while time.time() < deadline:
            if all(http_ok(p) for p in STOCK_PORTS) and os.path.exists("/tmp/klippy_uds"):
                break
            time.sleep(0.2)
        else:
            raise RuntimeError("mock stock services did not start")
        self.state = {}
        for kind, port, p in self.procs:
            st = starttime(p.pid)
            if st is None:
                raise RuntimeError("mock stock process missing starttime")
            self.state[p.pid] = (kind, port, st, cmdline(p.pid))

    def verify(self):
        problems = []
        for kind, port, p in self.procs:
            if p.poll() is not None:
                problems.append("stock %s pid %d exited rc=%s" % (kind, p.pid, p.returncode))
                continue
            st = starttime(p.pid)
            expected = self.state.get(p.pid)
            if not expected or st != expected[2] or cmdline(p.pid) != expected[3]:
                problems.append("stock %s pid %d identity changed" % (kind, p.pid))
        for port in STOCK_PORTS:
            if not http_ok(port):
                problems.append("stock port %d health failed" % port)
        try:
            if not stat.S_ISSOCK(os.stat("/tmp/klippy_uds").st_mode):
                problems.append("stock UDS not socket")
        except OSError:
            problems.append("stock UDS missing")
        return problems

    def stop(self):
        for _, _, p in self.procs:
            if p.poll() is None:
                p.terminate()
        deadline = time.time() + 5
        for _, _, p in self.procs:
            try:
                p.wait(timeout=max(0.1, deadline - time.time()))
            except Exception:
                p.kill()
                try:
                    p.wait(timeout=2)
                except Exception:
                    pass


class Runner:
    def __init__(self, scenario, duration, keep=0):
        self.logpath = "/tmp/runner-%s-%d.log" % (scenario, int(time.time()))
        self.log = open(self.logpath, "w")
        env = busy_env({"C3_PHYSICAL_TEST_CONFIRM": "YES",
                        "C3_DURATION": str(duration),
                        "C3_KEEP_TEST_DIR": str(keep)})
        self.proc = subprocess.Popen([BUSY, "sh", RUNNER], stdout=self.log,
                                     stderr=subprocess.STDOUT, env=env)
        self.duration = duration
        self.keep = keep

    def wait(self, timeout=600):
        try:
            rc = self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            rc = self.proc.wait()
            out = self._read()
            self.log.close()
            return -999, out
        out = self._read()
        self.log.close()
        return rc, out

    def _read(self):
        self.log.flush()
        try:
            with open(self.logpath) as f:
                return f.read()
        except Exception:
            return ""

    def wait_ready(self, timeout=180):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if os.path.isfile(os.path.join(TEST_ROOT, "STATUS")):
                return True
            if self.proc.poll() is not None:
                return False
            time.sleep(0.2)
        return False

    def wait_file(self, path, timeout=180):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if os.path.exists(path):
                return True
            if self.proc.poll() is not None:
                return False
            time.sleep(0.05)
        return False

    def send(self, sig):
        self.proc.send_signal(sig)

    def poll(self):
        return self.proc.poll()


class Checks:
    def __init__(self):
        self.items = []

    def add(self, name, ok, detail=""):
        self.items.append({"name": name, "ok": bool(ok), "detail": str(detail)[:800]})
        return bool(ok)

    def all_ok(self):
        return all(i["ok"] for i in self.items)


def start_holder():
    p = subprocess.Popen([PY, os.path.join(BASE, "port_holder.py"), "--port", "17125"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + 10
    while time.time() < deadline:
        s = socket.socket()
        s.settimeout(0.3)
        try:
            if s.connect_ex(("127.0.0.1", 17125)) == 0:
                return p
        finally:
            s.close()
        if p.poll() is not None:
            raise RuntimeError("port holder exited")
        time.sleep(0.1)
    p.kill()
    raise RuntimeError("port holder did not listen")


def stop_proc(p):
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()
            try:
                p.wait(timeout=2)
            except Exception:
                pass


def common_checks(checks, stock, sent_snap, extra_sentinels=None):
    checks.add("stock_services_unchanged", not stock.verify(), stock.verify())
    names = ["sentinel_outside"]
    checks.add("sentinel_outside_unchanged", sentinels_ok(sent_snap)[os.path.join(UDISK, "sentinel-outside.txt")])
    checks.add("preexisting_directory_unchanged", sentinels_ok(sent_snap)[os.path.join(UDISK, "pre-existing-dir", "keep.txt")])
    checks.add("no_test_processes_remain", not test_root_processes(), test_root_processes())
    if extra_sentinels:
        for name, ok in extra_sentinels.items():
            checks.add(name, ok)


def make_tar(path, required_only=False, evil_symlink=False):
    dirs = ["sonicpad-runtime/", "sonicpad-runtime/site/", "sonicpad-runtime/site/klipper/",
            "sonicpad-runtime/site/moonraker/", "sonicpad-runtime/site/python-can/",
            "sonicpad-runtime/site/guard/", "sonicpad-runtime/python/", "sonicpad-runtime/python/bin/",
            "sonicpad-runtime/klipper/", "sonicpad-runtime/klipper/klippy/",
            "sonicpad-runtime/dict/", "sonicpad-runtime/moonraker/",
            "sonicpad-runtime/moonraker/moonraker/", "sonicpad-runtime/lib/"]
    files = ["sonicpad-runtime/python/bin/python3.12",
             "sonicpad-runtime/klipper/klippy/klippy.py",
             "sonicpad-runtime/dict/klipper.dict",
             "sonicpad-runtime/moonraker/moonraker/moonraker.py",
             "sonicpad-runtime/site/guard/sitecustomize.py",
             "sonicpad-runtime/lib/libsodium.so.18"]
    with tarfile.open(path, "w:gz") as tf:
        for d in dirs:
            n = d.rstrip("/")
            ti = tarfile.TarInfo(n)
            ti.type = tarfile.DIRTYPE
            ti.mode = 0o755
            tf.addfile(ti)
        for name in files:
            ti = tarfile.TarInfo(name)
            ti.size = 0
            ti.mode = 0o644
            tf.addfile(ti, BytesIO(b""))
        if evil_symlink:
            ti = tarfile.TarInfo("sonicpad-runtime/python/escape")
            ti.type = tarfile.SYMTYPE
            ti.linkname = "../../../../etc/passwd"
            ti.mode = 0o777
            tf.addfile(ti)


def make_fake_proc(base, processes):
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base)
    for pid, comm, args, exe in processes:
        d = os.path.join(base, str(pid))
        os.makedirs(d)
        with open(os.path.join(d, "comm"), "w") as f:
            f.write(comm + "\n")
        if args is not None:
            with open(os.path.join(d, "cmdline"), "wb") as f:
                f.write(b"\0".join(a.encode() for a in args) + b"\0")
        if exe:
            os.symlink(exe, os.path.join(d, "exe"))


def make_fw_script(path, body):
    with open(path, "w") as f:
        f.write("#!/bin/sh\n" + body + "\n")
    os.chmod(path, 0o755)


def update_regression(checks):
    base = "/tmp/c3-update-regression"
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base)
    state = os.path.join(base, "state")
    os.makedirs(state)
    make_fw_script(os.path.join(base, "fw_safe"),
                   "printf 'boot_partition=bootA\\nswu_version=1.0.6.43.51\\n'")
    make_fw_script(os.path.join(base, "fw_pending"),
                   "printf 'boot_partition=bootA\\nswu_mode=stable,now_A_next_B\\n'")
    make_fw_script(os.path.join(base, "fw_bad"), "exit 1")
    init = (1, "init", ["/sbin/init"], "/sbin/init")
    watcher = (10, "swupdate-progre", ["/sbin/swupdate-progress", "-w"],
               "/sbin/swupdate-progress")
    real = (20, "swupdate", ["/sbin/swupdate", "-v", "-i", "/mnt/UDISK/fake.swu"],
            "/sbin/swupdate")
    wrapper = (30, "sh", ["/bin/sh", "/sbin/swupdate_cmd.sh", "-i",
                          "/mnt/UDISK/fake.swu"], "/bin/sh")
    ambiguous = (40, "swupdate", ["/sbin/swupdate", "-v"], None)
    cases = [
        ("no_updater", [init], "fw_safe", 0),
        ("passive_watcher", [watcher], "fw_safe", 0),
        ("real_swupdate", [real], "fw_safe", 1),
        ("watcher_and_active_updater", [watcher, real], "fw_safe", 1),
        ("active_vendor_wrapper", [wrapper], "fw_safe", 1),
        ("pending_update_transition", [init], "fw_pending", 1),
        ("ambiguous_process", [ambiguous], "fw_safe", 2),
        ("unreadable_firmware_env", [init], "fw_bad", 2),
    ]
    for name, procs, fw, expected in cases:
        proc = os.path.join(base, "proc-" + name)
        make_fake_proc(proc, procs)
        rc, out = run_capture(
            [BUSY, "sh", UPDATE_CHECK, proc, "/sbin/swupdate-progress",
             os.path.join(base, fw), state],
            env=busy_env(), timeout=30)
        checks.add("update_regression_" + name, rc == expected,
                   "expected=%d rc=%d out=%s" % (expected, rc, out[-300:]))


def start_fake_updater():
    path = "/tmp/fake-swupdate"
    with open(path, "w") as f:
        f.write("#!/bin/sh\nsleep 600\n")
    os.chmod(path, 0o755)
    return subprocess.Popen([path, "-v", "-i", "/mnt/UDISK/fake.swu"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_scenario(scenario):
    checks = Checks()
    stock = Stock()
    sent_snap = {}
    hold = None
    updater = None
    try:
        reset_udisk()
        install_fake_fw_printenv()
        if scenario == "memory-pressure":
            # The host must have mounted a normal fake meminfo and the same
            # file at /opt/fake_meminfo for this scenario.
            if not os.path.exists("/opt/fake_meminfo"):
                raise RuntimeError("memory-pressure scenario requires mounted fake meminfo")
            if "1433368" not in open("/proc/meminfo").read():
                raise RuntimeError("fake meminfo is not in its normal initial state")
        install_scripts(wrong_hash=(scenario == "wrong-hash"),
                        preexisting_root=(scenario == "existing-dir"))
        sent_snap = make_sentinels()
        if scenario == "existing-dir":
            pre_path = os.path.join(TEST_ROOT, "sentinel-preexisting.txt")
            pre_hash = sha256_file(pre_path)
        stock.start()

        # Verify the exact runner contains no G-code/heating/homing commands.
        static_bad = []
        for name in ("c3_physical_lib.sh", "c3_physical_preflight.sh",
                     "c3_physical_run.sh", "c3_physical_rollback.sh",
                     "c3_physical_monitor.py", "c3_physical_update_check.sh"):
            txt = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
            if re.search(r"/printer/gcode|M104|M140|M114|G28|M106|M107|G4\b|G1\b", txt):
                static_bad.append(name)
        checks.add("no_hardware_gcode_in_runner_and_monitor", not static_bad, static_bad)

        if scenario == "normal":
            r = Runner(scenario, 20, 0)
            rc, out = r.wait(400)
            checks.add("runner_completed", rc == 0 and "C3_PHYSICAL_TEST_COMPLETED" in out,
                       "rc=%s tail=%s" % (rc, out[-300:]))
            checks.add("owned_root_removed", not test_root_exists())
            common_checks(checks, stock, sent_snap)

        elif scenario == "existing-dir":
            r = Runner(scenario, 20, 0)
            rc, out = r.wait(200)
            checks.add("refused_existing_root", rc != 0 and ("already exists" in out or "refusing" in out.lower()),
                       "rc=%s tail=%s" % (rc, out[-300:]))
            checks.add("existing_root_preserved", test_root_exists())
            pre_path = os.path.join(TEST_ROOT, "sentinel-preexisting.txt")
            checks.add("preexisting_root_sentinel_unchanged",
                       os.path.isfile(pre_path) and sha256_file(pre_path) == pre_hash)
            common_checks(checks, stock, sent_snap)

        elif scenario == "wrong-hash":
            r = Runner(scenario, 20, 0)
            rc, out = r.wait(200)
            checks.add("wrong_hash_refused", rc != 0 and ("SHA-256 mismatch" in out or "bundle SHA-256" in out),
                       "rc=%s tail=%s" % (rc, out[-300:]))
            checks.add("owned_root_not_created", not test_root_exists())
            common_checks(checks, stock, sent_snap)

        elif scenario == "archive-layout":
            make_tar("/tmp/c3-bad-link.tar.gz", evil_symlink=True)
            rc, out = run_capture([BUSY, "sh", "-c",
                                   ". /mnt/UDISK/c3-physical/c3_physical_lib.sh; c3_validate_archive /tmp/c3-bad-link.tar.gz"],
                                  env=busy_env(), timeout=120)
            checks.add("bad_symlink_archive_rejected", rc != 0, "rc=%s out=%s" % (rc, out[-300:]))
            rc, out = run_capture([BUSY, "sh", "-c",
                                   ". /mnt/UDISK/c3-physical/c3_physical_lib.sh; c3_validate_archive /mnt/UDISK/c3-physical/runtime.tar.gz"],
                                  env=busy_env(), timeout=120)
            checks.add("actual_archive_layout_accepted", rc == 0, "rc=%s out=%s" % (rc, out[-300:]))
            checks.add("no_test_root_created", not test_root_exists())
            common_checks(checks, stock, sent_snap)

        elif scenario == "port-collision":
            hold = start_holder()
            r = Runner(scenario, 20, 0)
            rc, out = r.wait(200)
            checks.add("port_collision_refused", rc != 0 and ("17125" in out or "test port" in out),
                       "rc=%s tail=%s" % (rc, out[-300:]))
            checks.add("owned_root_not_created", not test_root_exists())
            common_checks(checks, stock, sent_snap)

        elif scenario == "failed-startup":
            r = Runner(scenario, 60, 0)
            if not r.wait_file(os.path.join(TEST_ROOT, "OWNER"), timeout=180):
                rc, out = r.wait(10)
                checks.add("failed_startup_setup_reached_owner", False, "rc=%s tail=%s" % (rc, out[-300:]))
            else:
                hold = start_holder()
                rc, out = r.wait(300)
                checks.add("startup_failure_detected", rc != 0 and "C3_PHYSICAL_TEST_FAILED" in out,
                           "rc=%s tail=%s" % (rc, out[-400:]))
                checks.add("owned_root_removed_after_startup_failure", not test_root_exists())
                common_checks(checks, stock, sent_snap)
            stop_proc(hold); hold = None

        elif scenario == "memory-pressure":
            r = Runner(scenario, 60, 0)
            if not r.wait_ready(180):
                rc, out = r.wait(10)
                checks.add("memory_pressure_setup_reached_ready", False,
                           "rc=%s tail=%s" % (rc, out[-300:]))
            else:
                low = ("MemTotal: 2030720 kB\nMemFree: 100000 kB\nMemAvailable: 100000 kB\n"
                       "Buffers: 10000 kB\nCached: 10000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")
                with open("/opt/fake_meminfo", "w") as f:
                    f.write(low)
                time.sleep(0.5)
                checks.add("fake_meminfo_updated", "MemAvailable: 100000" in open("/proc/meminfo").read())
                rc, out = r.wait(120)
                checks.add("memory_pressure_aborted", rc != 0 and "MemAvailable" in out,
                           "rc=%s tail=%s" % (rc, out[-500:]))
                checks.add("owned_root_removed_after_memory_abort", not test_root_exists())
                common_checks(checks, stock, sent_snap)

        elif scenario == "interruption":
            r = Runner(scenario, 60, 0)
            if not r.wait_ready(180):
                rc, out = r.wait(10)
                checks.add("interruption_setup_reached_ready", False, "rc=%s tail=%s" % (rc, out[-300:]))
            else:
                r.send(signal.SIGTERM)
                rc, out = r.wait(90)
                checks.add("interruption_handled", rc != 0 and "interrupted" in out and "CLEANUP" in out,
                           "rc=%s tail=%s" % (rc, out[-500:]))
                checks.add("owned_root_removed_after_interrupt", not test_root_exists())
                common_checks(checks, stock, sent_snap)

        elif scenario == "rollback-sigkill":
            r = Runner(scenario, 60, 0)
            if not r.wait_ready(180):
                rc, out = r.wait(10)
                checks.add("rollback_setup_reached_ready", False, "rc=%s tail=%s" % (rc, out[-300:]))
            else:
                r.send(signal.SIGKILL)
                rc, out = r.wait(30)
                checks.add("hard_kill_leaves_owned_root", test_root_exists(), "rc=%s" % rc)
                checks.add("hard_kill_leaves_test_processes", bool(test_root_processes()))
                rb_rc, rb_out = run_capture(
                    [BUSY, "sh", ROLLBACK],
                    env=busy_env({"C3_CONFIRM_ROLLBACK": "YES", "C3_KEEP_TEST_DIR": "0"}),
                    timeout=120)
                checks.add("rollback_helper_removed_root",
                           rb_rc == 0 and "removed owned test root" in rb_out,
                           "rc=%s out=%s" % (rb_rc, rb_out[-400:]))
                checks.add("owned_root_removed_after_rollback", not test_root_exists())
                common_checks(checks, stock, sent_snap)

        elif scenario == "duplicate":
            r1 = Runner(scenario, 60, 0)
            if not r1.wait_ready(180):
                rc, out = r1.wait(10)
                checks.add("duplicate_setup_reached_ready", False, "rc=%s tail=%s" % (rc, out[-300:]))
            else:
                r2 = Runner(scenario, 20, 0)
                rc2, out2 = r2.wait(120)
                checks.add("duplicate_refused", rc2 != 0 and test_root_exists(),
                           "rc=%s tail=%s" % (rc2, out2[-300:]))
                checks.add("first_runner_still_active", r1.poll() is None)
                r1.send(signal.SIGTERM)
                rc, out = r1.wait(90)
                checks.add("first_runner_cleaned_after_duplicate_test", rc != 0 and not test_root_exists(),
                           "rc=%s tail=%s" % (rc, out[-300:]))
                common_checks(checks, stock, sent_snap)

        elif scenario == "update-regression":
            update_regression(checks)
            checks.add("no_test_root_created", not test_root_exists())
            common_checks(checks, stock, sent_snap)

        elif scenario == "update-abort":
            r = Runner(scenario, 60, 0)
            if not r.wait_ready(180):
                rc, out = r.wait(10)
                checks.add("update_abort_setup_reached_ready", False,
                           "rc=%s tail=%s" % (rc, out[-300:]))
            else:
                updater = start_fake_updater()
                rc, out = r.wait(120)
                checks.add("update_activity_aborted",
                           rc != 0 and ("update" in out.lower()),
                           "rc=%s tail=%s" % (rc, out[-500:]))
                checks.add("owned_root_removed_after_update_abort", not test_root_exists())
                common_checks(checks, stock, sent_snap)

        elif scenario == "keep-rollback":
            r = Runner(scenario, 20, 1)
            rc, out = r.wait(400)
            checks.add("keep_run_completed", rc == 0 and "C3_PHYSICAL_TEST_COMPLETED" in out,
                       "rc=%s tail=%s" % (rc, out[-300:]))
            checks.add("owned_root_kept", test_root_exists())
            try:
                mlog = open(os.path.join(TEST_ROOT, "logs", "monitor.log")).read()
            except Exception as e:
                mlog = ""
                checks.add("monitor_log_readable", False, repr(e))
            else:
                lines = [ln for ln in mlog.splitlines() if "C3-PHYSICAL MONITOR" in ln]
                checks.add("monitor_checked_repeatedly", len(lines) >= 2, "lines=%d" % len(lines))
                checks.add("monitor_reported_no_failure",
                           "MONITOR FAILURE" not in mlog, mlog[-300:])
            checks.add("no_test_processes_after_keep", not test_root_processes(), test_root_processes())
            rb_rc, rb_out = run_capture(
                [BUSY, "sh", ROLLBACK],
                env=busy_env({"C3_CONFIRM_ROLLBACK": "YES", "C3_KEEP_TEST_DIR": "0"}),
                timeout=120)
            checks.add("rollback_removed_kept_root",
                       rb_rc == 0 and not test_root_exists(), "rc=%s out=%s" % (rb_rc, rb_out[-300:]))
            common_checks(checks, stock, sent_snap)

        else:
            raise RuntimeError("unknown scenario: " + scenario)

    except Exception as e:
        checks.add("driver_exception", False, repr(e))
    finally:
        if updater is not None:
            stop_proc(updater)
        if hold is not None:
            stop_proc(hold)
        stop_proc(None)
        stock.stop()
    result = {"scenario": scenario, "ok": checks.all_ok(), "checks": checks.items}
    print("REHEARSAL_RESULT_JSON:" + json.dumps(result), flush=True)
    return 0 if checks.all_ok() else 1


def main():
    if len(sys.argv) != 2:
        print("usage: driver.py SCENARIO", file=sys.stderr)
        return 2
    make_busybox_path()
    return run_scenario(sys.argv[1])


if __name__ == "__main__":
    sys.exit(main())
