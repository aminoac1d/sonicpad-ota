#!/usr/bin/env python3
"""Controlled restart and verification for the SonicPad runtime services.

Uses vendor Python 3.7 and OpenWrt init scripts. It validates every configured
printer instance before stopping anything, checks actual listeners/UDS/version
identity after start, and returns structured failures instead of discarding
errors. It never restarts the health supervisor, nginx, Django or vendor
hardware services.
"""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import printer_state as ps

DEFAULT_ROOT = "/mnt/UDISK/sonicpad"
INIT = Path("/etc/init.d")


def now_utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def read_version(path):
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except Exception:
        return None


def current_release(root):
    link = Path(root) / "current"
    if not link.is_symlink():
        return None
    path = link.resolve()
    if not path.is_dir():
        return None
    return path


def expected_versions(root):
    rel = current_release(root)
    if rel is None:
        return None
    return {
        "release": str(rel),
        "klipper": read_version(rel / "klipper/klippy/.version"),
        "moonraker": read_version(rel / "moonraker/moonraker/.version"),
        "builder_commit": _builder_commit(rel),
    }


def _builder_commit(rel):
    try:
        return json.loads((rel / "builder/mcu_builder/source.json").read_text()).get("commit")
    except Exception:
        return None


def port_open(port, timeout=0.3):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def http_json(port, path, timeout=3.0):
    return ps.http_json(port, path, timeout)


def builder_ready(timeout_check=True):
    try:
        h = http_json(8070, "/health", 2.0)
        return (h.get("status") == "ok" and
                h.get("service") == "sonicpad-mcu-builder")
    except Exception:
        return False


def builder_identity(commit):
    try:
        h = http_json(8070, "/health", 2.0)
        return (h.get("status") == "ok" and
                h.get("service") == "sonicpad-mcu-builder" and
                (not commit or h.get("source_commit") == commit))
    except Exception:
        return False


def proxy_ready():
    try:
        h = http_json(8005, "/__sonicpad_health", 2.0)
        return (h.get("status") == "ok" and
                h.get("service") == "sonicpad-routing-proxy")
    except Exception:
        return False


def slot_ready(slot_state, expected, require_klipper=True):
    probe = ps.probe_moonraker(slot_state["port"], 2.0)
    if not probe["reachable"]:
        return False, "Moonraker port %s unreachable" % slot_state["port"], probe
    if expected and expected.get("moonraker") and \
            probe.get("moonraker_version") != expected["moonraker"]:
        return False, "Moonraker version mismatch: %r" % (probe.get("moonraker_version"),), probe
    if slot_state["configured"] and require_klipper:
        if probe.get("klippy_connected") is not True:
            return False, "Klipper not connected", probe
        try:
            pinfo = http_json(slot_state["port"], "/printer/info", 2.0).get("result") or {}
            if expected and expected.get("klipper") and \
                    pinfo.get("software_version") != expected["klipper"]:
                return False, "Klipper version mismatch: %r" % (pinfo.get("software_version"),), probe
            if pinfo.get("config_file") and \
                    Path(pinfo["config_file"]).resolve() != Path(slot_state["printer_cfg"]).resolve():
                return False, "Klipper config path mismatch: %r" % (pinfo.get("config_file"),), probe
        except Exception as e:
            return False, "printer info failed: %s" % e, probe
    return True, "ok", probe


def verify_all(root=None, expected=None, check_klipper=True):
    root = root or DEFAULT_ROOT
    expected = expected or expected_versions(root)
    if expected is None:
        return {"ok": False, "errors": ["no active release"], "slots": [], "time_utc": now_utc()}
    state = ps.inspect_all()
    errors = []
    slot_results = []
    for s in state["slots"]:
        ready, reason, probe = slot_ready(s, expected, check_klipper)
        if s["configured"] and s["service_enabled"]:
            if not s["klipper_processes"] or not s["uds_exists"]:
                ready = False
                reason = "Klipper process/UDS missing"
        elif not s["configured"] and s["service_enabled"]:
            ready = ready  # Moonraker still expected; Klipper not expected.
        elif not s["service_enabled"]:
            ready = True
            reason = "unused/disabled slot"
        if not ready:
            errors.append("slot %d: %s" % (s["slot"], reason))
        slot_results.append({
            "slot": s["slot"],
            "configured": s["configured"],
            "service_enabled": s["service_enabled"],
            "port": s["port"],
            "uds": s["uds"],
            "state": s["state"],
            "ready": ready,
            "reason": reason,
            "probe": probe,
            "klipper_processes": s["klipper_processes"],
            "uds_exists": s["uds_exists"],
        })
    if not builder_identity(expected.get("builder_commit")):
        errors.append("MCU builder identity/readiness failed")
    if not proxy_ready():
        errors.append("routing proxy identity/readiness failed")
    return {
        "ok": not errors,
        "errors": errors,
        "slots": slot_results,
        "builder": builder_identity(expected.get("builder_commit")),
        "proxy": proxy_ready(),
        "expected": expected,
        "time_utc": now_utc(),
    }


def run_init(name, action, timeout=60):
    path = INIT / name
    if not path.is_file():
        return {"name": name, "action": action, "rc": 127,
                "output": "missing init script", "missing": True}
    env = dict(os.environ)
    env.setdefault("PATH", "/usr/sbin:/usr/bin:/sbin:/bin")
    try:
        p = subprocess.run([str(path), action], env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout)
        return {"name": name, "action": action, "rc": p.returncode,
                "output": p.stdout.decode("utf-8", "replace")[-2000:]}
    except subprocess.TimeoutExpired:
        return {"name": name, "action": action, "rc": 124,
                "output": "timeout after %s s" % timeout}
    except Exception as e:
        return {"name": name, "action": action, "rc": 1,
                "output": "%s: %s" % (type(e).__name__, e)}


def wait_for(predicate, timeout, interval=0.5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except Exception:
            pass
        time.sleep(interval)
    return False


def append_log(log_path, entry):
    try:
        log_path = Path(log_path)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(str(log_path), "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, sort_keys=True) + "\n")
    except Exception:
        pass


@contextlib.contextmanager
def operation_lock(root=DEFAULT_ROOT):
    root = Path(root).resolve()
    state = root / "state"
    state.mkdir(parents=True, exist_ok=True)
    with open(str(state / "service-control.lock"), "a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _slot_state_by_number(state):
    return {s["slot"]: s for s in state["slots"]}


def _service_process_counts(state):
    """Count known owned runtime service processes without trusting ports."""
    uds_targets = []
    moon_cfgs = []
    for s in state.get("slots", []):
        if s.get("configured") and s.get("service_enabled"):
            uds_targets.append(os.fsencode(s["uds"]))
        if s.get("service_enabled") and s.get("moonraker_cfg"):
            moon_cfgs.append(os.path.normpath(os.fsencode(s["moonraker_cfg"])))
    counts = {"klipper": 0, "moonraker": 0, "builder": 0, "proxy": 0}
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return counts
    for pid in pids:
        try:
            args = Path("/proc/%s/cmdline" % pid).read_bytes().split(b"\0")
        except OSError:
            continue
        if not args or not any(args):
            continue
        if any(b"klippy.py" in a for a in args) and \
                any(t in args for t in uds_targets):
            counts["klipper"] += 1
        if any(b"moonraker.py" in a for a in args) and any(
                os.path.normpath(a) == cfg for cfg in moon_cfgs):
            counts["moonraker"] += 1
        if any(b"mcu_builder.service" in a for a in args):
            counts["builder"] += 1
        if any(b"mcu_builder.routing_proxy" in a for a in args):
            counts["proxy"] += 1
    return counts


def stack_is_stopped(state=None):
    """Prove the owned runtime service stack is quiescent.

    A stale Klipper UDS with no process and no listener is not a running
    service; it is cleaned only later, after this proof, by bounded cleanup.
    """
    state = state or ps.inspect_all()
    if state.get("busy_slots") or state.get("unknown_slots"):
        return False
    for s in state.get("slots", []):
        if s.get("service_enabled") and port_open(s["port"]):
            return False
        if ps.klipper_process_count(s["uds"]) > 0:
            return False
        if ps.uds_is_live(s["uds"]):
            return False
    if port_open(8070) or port_open(8005):
        return False
    counts = _service_process_counts(state)
    return not any(counts.values())


def cleanup_stale_uds(state, result):
    """Remove only proven-stale root-owned Klipper sockets from known slots."""
    removed = []
    for s in state.get("slots", []):
        uds = s.get("uds")
        if not uds or not s.get("stale_uds"):
            continue
        if ps.klipper_process_count(uds) > 0:
            raise ValueError("refusing stale UDS cleanup with live Klipper: " + uds)
        if not ps.uds_is_stale(uds):
            raise ValueError("refusing UDS cleanup: socket is live or not a socket: " + uds)
        basename = os.path.basename(uds)
        if not basename.startswith("klippy_uds"):
            raise ValueError("refusing unreviewed UDS path: " + uds)
        try:
            st = os.lstat(uds)
        except OSError as exc:
            raise ValueError("cannot stat stale UDS %s: %s" % (uds, exc))
        if not stat.S_ISSOCK(st.st_mode):
            raise ValueError("refusing non-socket UDS cleanup: " + uds)
        if st.st_uid not in (0, os.geteuid()):
            raise ValueError("refusing UDS with unexpected owner: " + uds)
        os.unlink(uds)
        if os.path.lexists(uds):
            raise ValueError("stale UDS still exists after cleanup: " + uds)
        removed.append(uds)
    result["stale_uds_removed"] = removed
    return removed


def _pending_path(root):
    return Path(root) / ".phase3-restart-pending"


def _write_pending(root, reason):
    rel = current_release(root)
    name = rel.name if rel is not None else None
    path = _pending_path(root)
    tmp = path.with_name(path.name + ".tmp")
    data = {"schema": "sonicpad-restart-pending/1",
            "current": name, "reason": reason, "requested_utc": now_utc()}
    with open(str(tmp), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(str(tmp), str(path))


def _clear_pending(root):
    path = _pending_path(root)
    if not path.is_file() or path.is_symlink():
        return False
    try:
        data = json.loads(path.read_text("utf-8"))
    except Exception:
        return False
    rel = current_release(root)
    if data.get("current") and rel is not None and data.get("current") != rel.name:
        return False
    path.unlink()
    return True


def restart(root=DEFAULT_ROOT, allow_unknown=False, force=False,
            stop_timeout=20.0, ready_timeout=120.0, recover_stopped=False):
    root = Path(root).resolve()
    started = now_utc()
    log_path = root / "state/service_control.log"
    result = {
        "schema": "sonicpad-service-control/1",
        "started_utc": started,
        "root": str(root),
        "actions": [],
        "errors": [],
        "ok": False,
    }
    expected = expected_versions(root)
    if expected is None:
        result["errors"].append("no active release")
        append_log(log_path, result)
        return 1, result
    before = ps.inspect_all()
    result["before"] = before
    if before["busy_slots"]:
        result["errors"].append("printing/paused on slots %r; restart refused" % before["busy_slots"])
        append_log(log_path, result)
        return 10, result
    if recover_stopped:
        if before["unknown_slots"]:
            result["errors"].append(
                "bounded recovery refused: unknown printer state on slots %r" %
                before["unknown_slots"])
            append_log(log_path, result)
            return 13, result
        if not stack_is_stopped(before):
            result["errors"].append(
                "bounded recovery refused: service stack is not proven stopped")
            append_log(log_path, result)
            return 13, result
        result["recovery_mode"] = "proven-stopped"
    elif before["unknown_slots"] and not (allow_unknown or force):
        result["errors"].append("unknown printer state on slots %r; restart refused" % before["unknown_slots"])
        append_log(log_path, result)
        return 11, result
    elif before["unknown_slots"] and force:
        result.setdefault("warnings", []).append(
            "unknown state overridden by --force on slots %r" % before["unknown_slots"])

    slots = _slot_state_by_number(before)
    moon_slots = [s for s in before["slots"] if s["service_enabled"]]
    klipper_slots = [s for s in before["slots"]
                     if s["configured"] and s["service_enabled"]]

    if not recover_stopped:
        stop_names = ["sonicpad-routing-proxy", "sonicpad-builder"]
        stop_names += [s["moonraker_service"] for s in reversed(moon_slots)]
        stop_names += [s["klipper_service"] for s in reversed(klipper_slots)]
        for name in stop_names:
            if not (INIT / name).is_file():
                result["errors"].append("missing init script: " + name)
                continue
            call = run_init(name, "stop")
            result["actions"].append(call)
        # Verify the stopped state rather than trusting stop exit codes alone.
        # Stale sockets without a process/listener are not running services.
        def stopped():
            if port_open(8070) or port_open(8005):
                return False
            for s in before["slots"]:
                if s.get("service_enabled") and port_open(s["port"]):
                    return False
                if ps.klipper_process_count(s["uds"]) > 0:
                    return False
                if ps.uds_is_live(s["uds"]):
                    return False
            return not any(_service_process_counts(before).values())
        if not wait_for(stopped, stop_timeout, 0.5):
            result["errors"].append("services did not stop within %.0fs" % stop_timeout)
            try:
                _write_pending(root, "stop_timeout:%.0fs" % stop_timeout)
                result["restart_pending"] = True
            except Exception as exc:
                result["errors"].append("pending marker write failed: %s" % exc)
            append_log(log_path, result)
            return 1, result
    try:
        cleanup_stale_uds(ps.inspect_all(), result)
    except Exception as exc:
        result["errors"].append("stale UDS cleanup failed: %s" % exc)
        try:
            _write_pending(root, "stale_uds_cleanup_failed")
            result["restart_pending"] = True
        except Exception:
            pass
        append_log(log_path, result)
        return 1, result

    start_names = [s["klipper_service"] for s in klipper_slots]
    start_names += [s["moonraker_service"] for s in moon_slots]
    start_names += ["sonicpad-builder", "sonicpad-routing-proxy"]
    for name in start_names:
        if not (INIT / name).is_file():
            result["errors"].append("missing init script: " + name)
            continue
        call = run_init(name, "start")
        result["actions"].append(call)
        if call["rc"] != 0:
            result["errors"].append("start failed: %s rc=%s" % (name, call["rc"]))

    def ready():
        for s in before["slots"]:
            if not s["service_enabled"]:
                continue
            ok, reason, probe = slot_ready(s, expected, True)
            if s["configured"] and (not ps.klipper_process_count(s["uds"]) or
                                    not ps.uds_exists(s["uds"])):
                ok = False
                reason = "Klipper process/UDS missing"
            if not ok:
                return False
        return builder_identity(expected.get("builder_commit")) and proxy_ready()
    if not wait_for(ready, ready_timeout, 1.0):
        result["errors"].append("services did not become ready within %.0fs" % ready_timeout)
    result["verify"] = verify_all(str(root), expected)
    if not result["verify"]["ok"]:
        result["errors"].append("post-restart verification failed")
    result["finished_utc"] = now_utc()
    result["ok"] = not result["errors"]
    if result["ok"]:
        result["restart_pending"] = False
        try:
            if _clear_pending(root):
                result["pending_cleared"] = True
        except Exception as exc:
            result["warnings"] = result.get("warnings", []) + [
                "pending marker clear failed: %s" % exc]
    else:
        reason = "restart_failed"
        if result["errors"]:
            reason += ":" + result["errors"][0][:160]
        try:
            _write_pending(root, reason)
            result["restart_pending"] = True
        except Exception as exc:
            result["errors"].append("pending marker write failed: %s" % exc)
    append_log(log_path, result)
    return (0 if result["ok"] else 1), result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=DEFAULT_ROOT)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("restart")
    p.add_argument("--allow-unknown", action="store_true")
    p.add_argument("--force", action="store_true",
                   help="allow unknown states, never a confirmed printing/paused state")
    p.add_argument("--recover-stopped", action="store_true",
                   help="bounded recovery: start only from a proven quiescent stopped stack")
    sub.add_parser("verify")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    try:
        root.mkdir(parents=True, exist_ok=True)
        with operation_lock(root):
            if args.command == "restart":
                code, result = restart(root, allow_unknown=args.allow_unknown,
                                       force=args.force,
                                       recover_stopped=args.recover_stopped)
            elif args.command == "verify":
                result = verify_all(str(root))
                code = 0 if result["ok"] else 1
            else:
                code = 0
                result = ps.inspect_all()
    except BlockingIOError:
        print(json.dumps({"ok": False, "error": "another service-control operation is active"}),
              file=sys.stderr)
        return 12
    except Exception as e:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)},
                         sort_keys=True), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
