#!/usr/bin/env python3
"""Production runtime health monitor for the SonicPad RC1 release.

Runs with the preserved vendor Python 3.7 so it can roll back a release whose
private runtime is broken. It checks the active release, Moonraker HTTP, the
local MCU builder, and the routing-proxy listener. A newly activated release
is committed only after consecutive healthy samples; a failed trial restores
the previous release and restarts runtime services. Sampling uses a monotonic
fixed-rate schedule rather than sleeping an extra interval after each probe.
"""
import argparse
import calendar
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import phase3_release as rel


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def http_json(port, path, timeout=2.0):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read(262144)
        if resp.status != 200:
            raise RuntimeError("HTTP %d on %s" % (resp.status, path))
        return json.loads(body.decode("utf-8"))
    finally:
        conn.close()


def current_name(root):
    link = root / "current"
    if not link.is_symlink():
        return None
    target = os.readlink(str(link))
    if not target.startswith("releases/"):
        return None
    name = target[len("releases/"):]
    if not name or "/" in name:
        return None
    return name


def process_start_epoch(pid):
    try:
        with open("/proc/stat") as f:
            btime = None
            for line in f:
                if line.startswith("btime "):
                    btime = int(line.split()[1])
                    break
        if btime is None:
            return None
        with open("/proc/%s/stat" % pid) as f:
            stat = f.read()
        rest = stat[stat.rfind(")") + 2:].split()
        ticks = int(rest[19])
        return btime + ticks / float(os.sysconf("SC_CLK_TCK"))
    except Exception:
        return None


def release_python_processes(root, name, not_before=None):
    """Count processes using the active release Python.

    The executable inode check is authoritative on the device. The command-line
    match also works in QEMU/chroot test environments and is only used together
    with the trial-start timestamp when deciding whether a restart happened.
    """
    try:
        target = os.stat(str(root / "releases" / name / "python/bin/python3.12"))
    except OSError:
        return 0
    needles = (str(root / "current/python/bin/python3.12").encode(),
               str(root / "releases" / name / "python/bin/python3.12").encode())
    count = 0
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        matched = False
        try:
            st = os.stat("/proc/%s/exe" % pid)
        except OSError:
            st = None
        if st is not None and st.st_dev == target.st_dev and st.st_ino == target.st_ino:
            matched = True
        else:
            try:
                raw = Path("/proc/%s/cmdline" % pid).read_bytes()
            except Exception:
                raw = b""
            matched = any(needle in raw for needle in needles)
        if not matched:
            continue
        if not_before is not None:
            started = process_start_epoch(pid)
            if started is None or started < not_before - 2.0:
                continue
        count += 1
    return count


def klipper_running(root):
    needle = str(root / "current" / "klipper" / "klippy" / "klippy.py").encode()
    count = 0
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            raw = Path("/proc/%s/cmdline" % name).read_bytes()
        except Exception:
            continue
        if needle in raw:
            count += 1
    return count


def check_services(root, not_before=None):
    name = current_name(root)
    details = {"current": name, "moonraker": False, "builder": False,
               "proxy": False, "klipper_processes": klipper_running(root),
               "errors": []}
    if name is None:
        details["errors"].append("no active release")
        return False, details
    release_dir = root / "releases" / name
    if not (release_dir / "python/bin/python3.12").is_file():
        details["errors"].append("active release Python missing")
        return False, details
    details["release_python_processes"] = release_python_processes(
        root, name, not_before)
    if details["release_python_processes"] == 0:
        details["errors"].append("no process uses the active release Python")
    try:
        info = http_json(7125, "/server/info")
        result = info.get("result") or {}
        if "klippy_state" not in result:
            raise RuntimeError("Moonraker /server/info missing klippy_state")
        details["moonraker"] = True
        details["klippy_state"] = result.get("klippy_state")
        details["klippy_connected"] = result.get("klippy_connected")
    except Exception as e:
        details["errors"].append("moonraker: %s" % e)
    try:
        health = http_json(8070, "/health")
        source = json.loads((release_dir / "builder/mcu_builder/source.json").read_text())
        if (health.get("status") != "ok" or
                health.get("service") != "sonicpad-mcu-builder" or
                health.get("source_commit") != source.get("commit")):
            raise RuntimeError("builder identity mismatch")
        details["builder"] = True
    except Exception as e:
        details["errors"].append("builder: %s" % e)
    try:
        s = socket.create_connection(("127.0.0.1", 8005), timeout=2.0)
        s.close()
        details["proxy"] = True
    except Exception as e:
        details["errors"].append("proxy: %s" % e)
    return (details["moonraker"] and details["builder"] and
            details["proxy"] and not details["errors"]), details


def write_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, str(path))


def restart_services(script="/usr/lib/sonicpad/restart_runtime.sh"):
    if script and os.path.isfile(script):
        try:
            subprocess.call(["/bin/sh", script], timeout=90)
        except Exception:
            pass


def rollback_and_restart(root, mode, restart_script="/usr/lib/sonicpad/restart_runtime.sh"):
    if mode == "trial":
        rel.rollback_trial(root, allow_device=True)
    else:
        rel.rollback(root, allow_device=True)
    restart_services(restart_script)
    return rel.status(root, allow_device=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default="/mnt/UDISK/sonicpad")
    ap.add_argument("--interval", type=float, default=5.0)
    ap.add_argument("--trial-samples", type=int, default=3)
    ap.add_argument("--trial-timeout", type=float, default=60.0)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--state-file")
    ap.add_argument("--restart-script",
                    default="/usr/lib/sonicpad/restart_runtime.sh")
    args = ap.parse_args(argv)
    root = Path(args.root)
    if root.is_symlink():
        raise SystemExit("linked release root")
    root = root.resolve()
    state_path = Path(args.state_file) if args.state_file else root / "state/health.json"
    state = {
        "schema": "sonicpad-phase3-health/1",
        "root": str(root),
        "started_utc": utc_now(),
        "last_sample_utc": None,
        "sample_count": 0,
        "current": None,
        "healthy": False,
        "failure_streak": 0,
        "trial": None,
        "trial_healthy_samples": 0,
        "trial_result": None,
        "intervals": [],
        "last_error": None,
        "sampling": {"configured_interval_s": args.interval,
                     "sample_count": 0, "min_interval_s": None,
                     "max_interval_s": None, "mean_interval_s": None},
    }
    trial = None
    trial_started = None
    trial_healthy = 0
    failure_streak = 0
    next_deadline = time.monotonic()
    last_sample_mono = None
    interval_total = 0.0
    interval_count = 0
    interval_min = None
    interval_max = None
    try:
        if (root / ".phase3-trial").is_file():
            trial = json.loads((root / ".phase3-trial").read_text())
            trial_started = time.monotonic()
            # Verify the candidate once before allowing it to be committed.
            try:
                rel.verify(root, trial.get("current"))
            except Exception as e:
                state["last_error"] = "trial release verification failed: %s" % e
                try:
                    rollback_and_restart(root, "trial", args.restart_script)
                    trial = None
                    trial_started = None
                    trial_healthy = 0
                except Exception as re:
                    state["last_error"] += "; rollback failed: %s" % re
        while True:
            sample_start = time.monotonic()
            if last_sample_mono is not None:
                delta = sample_start - last_sample_mono
                interval_total += delta
                interval_count += 1
                interval_min = delta if interval_min is None else min(interval_min, delta)
                interval_max = delta if interval_max is None else max(interval_max, delta)
            last_sample_mono = sample_start
            state["sample_count"] += 1
            state["last_sample_utc"] = utc_now()
            state["current"] = current_name(root)
            marker = root / ".phase3-trial"
            if trial is None and marker.is_file():
                try:
                    trial = json.loads(marker.read_text())
                    trial_started = time.monotonic()
                    trial_healthy = 0
                    rel.verify(root, trial.get("current"))
                except Exception as e:
                    state["last_error"] = "new trial invalid: %s" % e
                    trial = None
            not_before = None
            if trial is not None:
                try:
                    started = trial.get("started_utc")
                    if started:
                        not_before = calendar.timegm(
                            time.strptime(started, "%Y-%m-%dT%H:%M:%SZ"))
                except Exception:
                    not_before = None
            healthy, details = check_services(root, not_before)
            state["healthy"] = healthy
            state["details"] = details
            state["last_error"] = "; ".join(details.get("errors", [])) or None
            if not healthy:
                failure_streak += 1
            else:
                failure_streak = 0
            state["failure_streak"] = failure_streak

            if trial is not None:
                state["trial"] = trial.get("current")
                if healthy:
                    trial_healthy += 1
                else:
                    trial_healthy = 0
                state["trial_healthy_samples"] = trial_healthy
                if trial_healthy >= args.trial_samples:
                    try:
                        rel.commit_trial(root, allow_device=True)
                        state["trial_result"] = "committed"
                    except Exception as e:
                        state["trial_result"] = "commit failed: %s" % e
                    trial = None
                    trial_started = None
                    trial_healthy = 0
                elif (trial_started is not None and
                      time.monotonic() - trial_started >= args.trial_timeout):
                    try:
                        rollback_and_restart(root, "trial", args.restart_script)
                        state["trial_result"] = "rolled back"
                    except Exception as e:
                        state["trial_result"] = "rollback failed: %s" % e
                    trial = None
                    trial_started = None
                    trial_healthy = 0
            else:
                state["trial"] = None
                state["trial_healthy_samples"] = 0

            state["sampling"] = {
                "configured_interval_s": args.interval,
                "sample_count": state["sample_count"],
                "min_interval_s": None if interval_min is None else round(interval_min, 3),
                "max_interval_s": None if interval_max is None else round(interval_max, 3),
                "mean_interval_s": None if not interval_count else round(interval_total / interval_count, 3),
            }
            write_state(state_path, state)
            print(json.dumps({"sample": state["sample_count"],
                              "current": state["current"],
                              "healthy": healthy,
                              "trial": state["trial"],
                              "failure_streak": failure_streak}, sort_keys=True),
                  flush=True)
            if args.once:
                return 0 if healthy else 1
            next_deadline += args.interval
            now = time.monotonic()
            if next_deadline <= now:
                next_deadline = now + args.interval
            while True:
                remaining = next_deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(remaining, 1.0))
    except KeyboardInterrupt:
        return 0
    except Exception as e:
        state["last_error"] = "%s: %s" % (type(e).__name__, e)
        write_state(state_path, state)
        return 1


if __name__ == "__main__":
    sys.exit(main())
