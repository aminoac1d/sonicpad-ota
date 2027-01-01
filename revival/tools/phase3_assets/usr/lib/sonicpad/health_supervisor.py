#!/usr/bin/env python3
"""Production health monitor for SonicPad runtime releases.

Runs with preserved vendor Python 3.7 so a release whose private runtime is
broken can still be rolled back. It checks every configured/enabled printer
instance, the builder and the routing proxy, verifies active-release process
identity, and only commits a release trial after consecutive healthy samples.
A failed trial is rolled back only when it is safe to restart services: if any
instance is printing/paused, or its state cannot be determined while Klipper is
still running, rollback is deferred instead of interrupting a print.
"""
import argparse
import calendar
import json
import os
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import phase3_release as rel
import printer_state as ps
import service_control as sc

DEFAULT_TRIAL_TIMEOUT = 180.0


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def uptime_seconds():
    try:
        with open("/proc/uptime") as f:
            return float(f.read().split()[0])
    except Exception:
        return None


def current_name(root):
    link = Path(root) / "current"
    if not link.is_symlink():
        return None
    target = os.readlink(str(link))
    if not target.startswith("releases/"):
        return None
    name = target[len("releases/"):]
    if not name or "/" in name:
        return None
    return name


def process_start_uptime(pid):
    try:
        with open("/proc/%s/stat" % pid) as f:
            stat = f.read()
        rest = stat[stat.rfind(")") + 2:].split()
        ticks = int(rest[19])
        return ticks / float(os.sysconf("SC_CLK_TCK"))
    except Exception:
        return None


def process_args(pid):
    try:
        return Path("/proc/%s/cmdline" % pid).read_bytes().split(b"\0")
    except Exception:
        return []


def process_uses_release(pid, root, name, args, not_before_uptime=None):
    try:
        target = os.stat(str(Path(root) / "releases" / name / "python/bin/python3.12"))
    except OSError:
        return False
    matched = False
    try:
        st = os.stat("/proc/%s/exe" % pid)
        if st.st_dev == target.st_dev and st.st_ino == target.st_ino:
            matched = True
    except OSError:
        pass
    if not matched:
        needles = (
            str(Path(root) / "current/python/bin/python3.12").encode(),
            str(Path(root) / "releases" / name / "python/bin/python3.12").encode(),
        )
        matched = any(needle in a for a in args for needle in needles)
    if not matched:
        return False
    if not_before_uptime is not None:
        started = process_start_uptime(pid)
        if started is None or started < not_before_uptime - 2.0:
            return False
    return True


def release_python_processes(root, name, not_before_uptime=None):
    target_path = Path(root) / "releases" / name / "python/bin/python3.12"
    try:
        target = os.stat(str(target_path))
    except OSError:
        return 0
    count = 0
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        args = process_args(pid)
        if not args:
            continue
        if process_uses_release(pid, root, name, args, not_before_uptime):
            count += 1
    return count


def service_fresh_count(root, name, matcher, not_before_uptime=None):
    count = 0
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        args = process_args(pid)
        if not args:
            continue
        if not matcher(args):
            continue
        if process_uses_release(pid, root, name, args, not_before_uptime):
            count += 1
    return count


def klipper_matcher(uds):
    target = uds.encode()

    def match(args):
        return target in args and any(b"klippy.py" in a for a in args)
    return match


def moonraker_matcher(cfg):
    target = os.path.normpath(os.fsencode(cfg))

    def match(args):
        if not any(b"moonraker.py" in a for a in args):
            return False
        return any(a and os.path.normpath(a) == target for a in args)
    return match


def builder_matcher(args):
    return b"mcu_builder.service" in args


def proxy_matcher(args):
    return b"mcu_builder.routing_proxy" in args


def check_services(root, not_before_uptime=None):
    root = Path(root)
    name = current_name(root)
    details = {
        "current": name,
        "errors": [],
        "freshness": {},
        "moonraker": False,
        "builder": False,
        "proxy": False,
    }
    if name is None:
        details["errors"].append("no active release")
        return False, details
    release_dir = root / "releases" / name
    if not (release_dir / "python/bin/python3.12").is_file():
        details["errors"].append("active release Python missing")
        return False, details
    expected = sc.expected_versions(str(root))
    verify = sc.verify_all(str(root), expected)
    safety = ps.inspect_all()
    details["verify"] = verify
    details["safety"] = safety
    details["configured_slots"] = safety.get("configured_slots")
    details["unused_slots"] = safety.get("unused_slots")
    details["busy_slots"] = safety.get("busy_slots")
    details["unknown_slots"] = safety.get("unknown_slots")
    details["failed_slots"] = safety.get("failed_slots")
    # A configured printer whose Klipper instance is halted/error must never
    # be reported as healthy.  Process freshness and port checks alone cannot
    # see a config load error (e.g. a missing [include]); inspect the actual
    # Klipper state returned by Moonraker and fail closed until it is ready.
    klipper_errors, expected_offline, unexpected_klipper = classify_klipper(safety)
    details["klipper_errors"] = klipper_errors
    details["expected_offline_slots"] = expected_offline
    details["unexpected_klipper_errors"] = unexpected_klipper
    details["errors"].extend(klipper_errors)
    compat = check_klipper_compat(root, safety)
    details["klipper_compat"] = compat
    details["compat_errors"] = compat.get("errors", [])
    details["errors"].extend(details["compat_errors"])
    details["moonraker"] = bool(verify.get("ok"))
    details["builder"] = bool(verify.get("builder"))
    details["proxy"] = bool(verify.get("proxy"))
    fresh = {}
    for s in safety["slots"]:
        slot = s["slot"]
        if s["configured"] and s["service_enabled"]:
            fresh["klipper_slot_%d" % slot] = service_fresh_count(
                root, name, klipper_matcher(s["uds"]), not_before_uptime)
        if s["service_enabled"]:
            fresh["moonraker_slot_%d" % slot] = service_fresh_count(
                root, name, moonraker_matcher(s["moonraker_cfg"]), not_before_uptime)
    fresh["builder"] = service_fresh_count(
        root, name, builder_matcher, not_before_uptime)
    fresh["proxy"] = service_fresh_count(
        root, name, proxy_matcher, not_before_uptime)
    details["freshness"] = fresh
    details["release_python_processes"] = release_python_processes(
        root, name, not_before_uptime)
    for key, count in fresh.items():
        if count <= 0:
            details["errors"].append("no fresh active-release process for %s" % key)
    details["errors"].extend(verify.get("errors") or [])
    fresh_ok = not any("fresh active-release" in e for e in details["errors"])
    # Keep ``healthy`` honest: a registered printer that is merely disconnected
    # is still not ready and must not be shown as healthy.  Separately expose
    # infrastructure health so the trial machinery does not roll back a good
    # release solely because an expected printer is offline.
    infrastructure_ok = bool(
        verify.get("ok") and fresh_ok and not unexpected_klipper and
        not details["compat_errors"] and
        not safety.get("busy_slots") and not safety.get("unknown_slots"))
    details["infrastructure_ok"] = infrastructure_ok
    healthy = bool(verify.get("ok") and not klipper_errors and fresh_ok and
                   not details["compat_errors"])
    return healthy, details


def _pid_is_klipper(pid, slot):
    """Return True only when pid is a live klippy.py for the expected slot."""
    try:
        pid = int(pid)
        if pid <= 0:
            return False
        raw = Path("/proc/%d/cmdline" % pid).read_bytes()
        args = raw.split(b"\0")
        if not any(b"klippy.py" in a for a in args):
            return False
        suffix = "" if int(slot) == 1 else str(int(slot))
        target = ("/tmp/klippy_uds" + suffix).encode()
        return target in args
    except Exception:
        return False


def check_klipper_compat(root, safety, rootfs=None):
    """Verify Phase 3M Klipper patches loaded for the active rootfs runtime.

    The requirement marker is installed into the rootfs by the build.  An
    older runtime fallback (active release != marker runtime) is deliberately
    exempt so rollback to rc4/previous release still works.  Missing,
    partial or stale capability status is an infrastructure failure and can
    never produce a false trial pass.
    """
    rootfs = Path(rootfs if rootfs is not None else
                  os.environ.get("SONICPAD_ROOTFS", "/"))
    marker = rootfs / "etc/sonicpad-klipper-compat.json"
    result = {"expected": False, "ok": True, "errors": [], "slots": {}}
    if not marker.is_file():
        result["note"] = "no Klipper compatibility requirement in this rootfs"
        return result
    try:
        import json as _json
        doc = _json.loads(marker.read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or doc.get("schema") != "sonicpad-klipper-compat-requirement/1":
            raise ValueError("unexpected requirement marker schema")
        runtime = doc.get("runtime")
        if not runtime:
            raise ValueError("requirement marker lacks runtime")
        active = current_name(root)
        if active != runtime:
            result["note"] = "active release %r differs from rootfs runtime %r (fallback exempt)" % (
                active, runtime)
            return result
        result["expected"] = True
        udisk_root = Path(root) if Path(root).name == "sonicpad" else Path(root) / "sonicpad"
        for slot_info in safety.get("slots", []):
            if not (slot_info.get("configured") and slot_info.get("service_enabled")):
                continue
            slot = int(slot_info["slot"])
            row = {"slot": slot}
            result["slots"][str(slot)] = row
            p = udisk_root / "state" / ("klipper-compat-slot%d.json" % slot)
            try:
                status = _json.loads(p.read_text(encoding="utf-8"))
            except Exception as exc:
                row["ok"] = False
                row["error"] = "capability status missing/unreadable: %s: %s" % (
                    type(exc).__name__, exc)
                result["errors"].append("slot %d: %s" % (slot, row["error"]))
                result["ok"] = False
                continue
            patches = status.get("patches") if isinstance(status, dict) else None
            commands = status.get("commands") if isinstance(status, dict) else None
            errors = status.get("errors") if isinstance(status, dict) else None
            checks = [
                isinstance(status, dict) and status.get("schema") == "sonicpad-klipper-compat-status/1",
                isinstance(status, dict) and status.get("ok") is True,
                isinstance(status, dict) and status.get("slot") == slot,
                isinstance(status, dict) and bool(status.get("serial")),
                isinstance(patches, dict) and all(patches.get(m) is True for m in
                                                  ("gcode_move", "pause_resume", "virtual_sdcard")),
                isinstance(commands, dict) and all(commands.get(c) in ("registered", "existing")
                                                  for c in ("M600", "SWAP_RESUME")),
                isinstance(errors, list) and not errors,
                isinstance(status, dict) and _pid_is_klipper(status.get("pid"), slot),
            ]
            row["ok"] = all(checks)
            if not row["ok"]:
                row["error"] = "partial/missing Klipper compatibility verification"
                result["errors"].append("slot %d: %s" % (slot, row["error"]))
                result["ok"] = False
        return result
    except Exception as exc:
        result["errors"].append("Klipper compatibility requirement invalid: %s: %s" % (
            type(exc).__name__, exc))
        result["ok"] = False
        return result


def _expected_serial_link(slot):
    try:
        slot = int(slot)
    except (TypeError, ValueError):
        return None
    if slot < 1 or slot > 4:
        return None
    return "/dev/serial/by-id/usb_serial_%d" % slot


def is_expected_offline_slot(slot_info):
    """True only for a configured printer whose MCU serial link is absent.

    A real Klipper failure (missing include, config error, MCU communication
    failure while the serial device exists) is never classified expected
    offline.  The match is deliberately narrow: Moonraker/Klipper must be
    reachable, print_stats must be known idle, the Klipper message must be the
    native "Unable to connect" failure, and the slot's expected USB serial
    symlink must be absent.
    """
    if not (slot_info.get("configured") and slot_info.get("service_enabled")):
        return False
    probe = slot_info.get("probe") or {}
    if probe.get("reachable") is not True or probe.get("klippy_connected") is not True:
        return False
    kstate = probe.get("klipper_state") or probe.get("klippy_state")
    if kstate != "error":
        return False
    if probe.get("print_state") not in ("standby", "complete", "cancelled"):
        return False
    message = (probe.get("klipper_state_message") or "").lower()
    if "unable to connect" not in message and "failed to connect" not in message:
        return False
    link = _expected_serial_link(slot_info.get("slot"))
    if link is None or os.path.exists(link):
        return False
    return True


def classify_klipper(safety):
    """Return (all klipper errors, expected-offline slots, unexpected slots)."""
    errors = []
    expected = []
    unexpected = []
    for s in safety.get("slots", []):
        if not (s.get("configured") and s.get("service_enabled")):
            continue
        probe = s.get("probe") or {}
        kstate = probe.get("klipper_state") or probe.get("klippy_state")
        connected = probe.get("klippy_connected")
        if kstate == "ready" and connected is True:
            continue
        message = probe.get("klipper_state_message") or ""
        detail = next((line.strip() for line in message.splitlines() if line.strip()), "")
        if not detail:
            detail = "klippy_state=%r klippy_connected=%r" % (kstate, connected)
        errors.append("slot %d: Klipper not ready: %s" % (s["slot"], detail))
        if is_expected_offline_slot(s):
            expected.append(s["slot"])
        else:
            unexpected.append(s["slot"])
    return errors, expected, unexpected


def trial_eligible(details, trial):
    """Whether a release trial may count this sample toward commit.

    Infrastructure must be healthy and no printer busy/unknown.  Expected
    offline registered printers do not block commit; unexpected Klipper errors
    (already reflected in infrastructure_ok) do.  A pending rollback request
    disables commit until the deferred rollback is retried.
    """
    return bool(
        details.get("infrastructure_ok") and
        not details.get("busy_slots") and
        not details.get("unknown_slots") and
        not (trial or {}).get("rollback_requested"))


def quarantine_marker(root, reason):
    marker = Path(root) / ".phase3-trial"
    if marker.is_file():
        dest = Path(root) / (".phase3-trial.corrupt." + str(int(time.time())))
        try:
            os.replace(str(marker), str(dest))
            return str(dest)
        except OSError:
            return None
    return None


def load_trial(root):
    marker = Path(root) / ".phase3-trial"
    if not marker.is_file():
        return None, None
    try:
        data = json.loads(marker.read_text())
        if not isinstance(data, dict) or not data.get("current"):
            raise ValueError("missing trial current")
        return data, None
    except Exception as e:
        dest = quarantine_marker(root, str(e))
        return None, "corrupt trial marker quarantined: %s" % dest


def trial_start_uptime(trial, marker):
    value = trial.get("started_uptime")
    try:
        return float(value)
    except (TypeError, ValueError):
        pass
    started = trial.get("started_utc")
    if started:
        try:
            epoch = calendar.timegm(time.strptime(started, "%Y-%m-%dT%H:%M:%SZ"))
            boot_epoch = time.time() - (uptime_seconds() or 0)
            return max(0.0, epoch - boot_epoch)
        except Exception:
            pass
    try:
        age = max(0.0, time.time() - marker.stat().st_mtime)
        up = uptime_seconds()
        if up is not None:
            return max(0.0, up - age)
        return 0.0
    except Exception:
        return 0.0


def marker_write(root, trial):
    try:
        rel.write_json(Path(root) / ".phase3-trial", trial)
        return True
    except Exception:
        return False


def attempt_rollback(root, trial, restart_script=None, allow_expected_offline=True):
    """Restore the previous release and restart only if all printers are safe.

    An expected-offline registered printer (MCU USB serial link absent) is not
    by itself a release failure.  On the generic timeout path defer instead of
    rolling back a healthy release.  A failed release verification passes
    ``allow_expected_offline=False`` so a real infrastructure failure still
    rolls back even when a printer is offline.
    """
    safety = ps.inspect_all()
    if safety.get("busy_slots"):
        return "deferred_busy", safety
    if safety.get("unknown_slots"):
        return "deferred_unknown", safety
    _kerrors, expected, unexpected = classify_klipper(safety)
    if allow_expected_offline and expected and not unexpected:
        return "deferred_expected_offline", safety
    try:
        with sc.operation_lock(root):
            safety2 = ps.inspect_all()
            if safety2.get("busy_slots"):
                return "deferred_busy", safety2
            if safety2.get("unknown_slots"):
                return "deferred_unknown", safety2
            _kerrors2, expected2, unexpected2 = classify_klipper(safety2)
            if allow_expected_offline and expected2 and not unexpected2:
                return "deferred_expected_offline", safety2
            current = current_name(root)
            if trial.get("current") != current:
                quarantine_marker(root, "trial current mismatch")
                return "stale_marker", safety2
            rel.rollback_trial(root, allow_device=True)
            if restart_script:
                p = subprocess.run(["/bin/sh", restart_script], stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, timeout=180)
                if p.returncode != 0:
                    return "restart_failed:%s" % p.returncode, safety2
                return "rolled_back", safety2
            if sc.stack_is_stopped(safety2):
                code, result = sc.restart(root, allow_unknown=False,
                                          force=False, recover_stopped=True)
            else:
                code, result = sc.restart(root, allow_unknown=False, force=False)
            if code == 0:
                return "rolled_back", result
            # Rollback pointer is restored but services may be stopped; persist
            # a restart-pending marker and retry on later safe samples.
            try:
                rel.write_json(Path(root) / ".phase3-restart-pending", {
                    "current": current_name(root),
                    "reason": "restart_failed:%s" % code,
                    "requested_utc": utc_now(),
                })
            except Exception:
                pass
            return "restart_pending", result
    except BlockingIOError:
        return "deferred_lock", safety
    except Exception as e:
        return "rollback_error:%s:%s" % (type(e).__name__, e), safety


def retry_restart_pending(root, state):
    pending = Path(root) / ".phase3-restart-pending"
    state["restart_pending"] = pending.is_file()
    if not pending.is_file():
        return
    try:
        data = json.loads(pending.read_text())
        current = current_name(root)
        if data.get("current") and data.get("current") != current:
            pending.unlink()
            state["restart_retry_result"] = "stale_pending_removed"
            return
        with sc.operation_lock(root):
            safety = ps.inspect_all()
            if safety.get("busy_slots") or safety.get("unknown_slots"):
                state["restart_retry_result"] = "deferred"
                return
            # A failed rollback restart can leave a stopped stack.  Recover it
            # only after proving no owned service process/listener remains;
            # otherwise perform the normal stop/start transaction.
            if sc.stack_is_stopped(safety):
                code, result = sc.restart(root, allow_unknown=False,
                                          force=False, recover_stopped=True)
                state["restart_retry_mode"] = "proven-stopped"
            else:
                code, result = sc.restart(root, allow_unknown=False, force=False)
                state["restart_retry_mode"] = "normal"
            if code == 0:
                pending.unlink()
                state["restart_retry_result"] = "restarted"
            else:
                state["restart_retry_result"] = "failed:%s" % code
    except BlockingIOError:
        state["restart_retry_result"] = "deferred_lock"
    except Exception as e:
        state["restart_retry_result"] = "error:%s:%s" % (type(e).__name__, e)
    state["restart_pending"] = pending.is_file()


def write_state(path, state):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, str(path))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default="/mnt/UDISK/sonicpad")
    ap.add_argument("--interval", type=float, default=5.0)
    ap.add_argument("--trial-samples", type=int, default=3)
    # Cold service startup (four Moonraker instances, Klipper/MCU and the
    # compatibility loader) can legitimately take tens of seconds.  A 60 s
    # window from activation rolled back a healthy RC8 while Klipper was still
    # becoming ready; keep the trial bounded at 180 s.
    ap.add_argument("--trial-timeout", type=float,
                    default=DEFAULT_TRIAL_TIMEOUT)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--state-file")
    ap.add_argument("--restart-script",
                    default="",
                    help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    root = Path(args.root)
    if root.is_symlink():
        raise SystemExit("linked release root")
    root = root.resolve()
    state_path = Path(args.state_file) if args.state_file else root / "state/health.json"
    state = {
        "schema": "sonicpad-phase3-health/2",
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
        "last_error": None,
        "installed_rootfs": None,
        "installed_runtime": None,
        "effective_runtime": None,
        "runtime_mismatch": None,
        "rejection": None,
        "sampling": {"configured_interval_s": args.interval,
                     "sample_count": 0, "min_interval_s": None,
                     "max_interval_s": None, "mean_interval_s": None},
    }
    trial = None
    trial_verified = False
    failure_streak = 0
    next_deadline = time.monotonic()
    last_sample_mono = None
    interval_total = 0.0
    interval_count = 0
    interval_min = None
    interval_max = None
    try:
        trial, trial_error = load_trial(root)
        if trial_error:
            state["last_error"] = trial_error
        if trial is not None and trial.get("boot_id") and \
                trial.get("boot_id") != rel.boot_id():
            quarantine_marker(root, "trial marker from different boot")
            state["trial_result"] = "stale boot trial marker quarantined"
            trial = None
        if trial is not None:
            state["trial"] = trial.get("current")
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

            if trial is None:
                loaded, load_error = load_trial(root)
                if load_error:
                    state["last_error"] = load_error
                if loaded is not None:
                    if loaded.get("boot_id") and \
                            loaded.get("boot_id") != rel.boot_id():
                        quarantine_marker(root, "trial marker from different boot")
                        state["trial_result"] = "stale boot trial marker quarantined"
                        loaded = None
                if loaded is not None:
                    trial = loaded
                    trial_verified = False
                    state["trial"] = trial.get("current")
            marker = root / ".phase3-trial"
            start_uptime = trial_start_uptime(trial, marker) if trial is not None else None
            try:
                identity = rel.write_runtime_identity(root) or rel.runtime_identity(root)
                state["installed_rootfs"] = identity.get("installed_rootfs")
                state["installed_runtime"] = identity.get("installed_runtime")
                state["effective_runtime"] = identity.get("effective_runtime")
                state["runtime_mismatch"] = identity.get("mismatch")
                state["rejection"] = identity.get("rejected")
            except Exception:
                pass
            healthy, details = check_services(root, start_uptime)
            state["healthy"] = healthy
            state["details"] = details
            state["infrastructure_ok"] = details.get("infrastructure_ok")
            state["expected_offline_slots"] = details.get("expected_offline_slots", [])
            state["unexpected_klipper_errors"] = details.get("unexpected_klipper_errors", [])
            state["last_error"] = "; ".join(details.get("errors", [])) or state.get("last_error")
            if not healthy:
                failure_streak += 1
            else:
                failure_streak = 0
            state["failure_streak"] = failure_streak

            if trial is not None:
                state["trial"] = trial.get("current")
                if trial.get("current") != state["current"]:
                    quarantine_marker(root, "trial current mismatch")
                    state["trial_result"] = "stale marker quarantined"
                    trial = None
                else:
                    if not trial_verified:
                        try:
                            rel.verify(root, trial.get("current"))
                            trial_verified = True
                        except Exception as e:
                            state["last_error"] = "trial release verify failed: %s" % e
                            outcome, extra = attempt_rollback(
                                root, trial, args.restart_script,
                                allow_expected_offline=False)
                            state["trial_result"] = outcome
                            state["rollback_details"] = extra
                            if outcome == "rolled_back":
                                trial = None
                                trial_verified = False
                            elif outcome in ("deferred_busy", "deferred_unknown", "deferred_lock"):
                                # Keep the broken trial; retry when it is safe.
                                state["trial"] = trial.get("current")
                            else:
                                trial = None
                                trial_verified = False
                    if trial is not None:
                        # Trial eligibility is separate from user-facing
                        # health: expected-offline printers keep healthy=false
                        # but must not roll back a good release.
                        eligible = (trial_eligible(details, trial) and
                                    start_uptime is not None)
                        if eligible:
                            trial["healthy_samples"] = int(trial.get("healthy_samples", 0)) + 1
                        else:
                            trial["healthy_samples"] = 0
                        trial["last_sample_utc"] = utc_now()
                        trial["last_detail"] = (details.get("errors") or [])[:4]
                        marker_write(root, trial)
                        state["trial_healthy_samples"] = int(trial.get("healthy_samples", 0))
                        now_uptime = uptime_seconds()
                        elapsed = None
                        if now_uptime is not None and start_uptime is not None:
                            elapsed = now_uptime - start_uptime
                            if elapsed < 0:
                                elapsed = args.trial_timeout
                        elif trial.get("started_utc"):
                            try:
                                epoch = calendar.timegm(time.strptime(
                                    trial["started_utc"], "%Y-%m-%dT%H:%M:%SZ"))
                                elapsed = time.time() - epoch
                            except Exception:
                                elapsed = 0.0
                        if (eligible and
                                int(trial.get("healthy_samples", 0)) >= args.trial_samples):
                            try:
                                rel.commit_trial(root, allow_device=True)
                                state["trial_result"] = "committed"
                            except Exception as e:
                                state["trial_result"] = "commit failed: %s" % e
                            trial = None
                            trial_verified = False
                            state["trial"] = None
                            state["trial_healthy_samples"] = 0
                        elif (elapsed is not None and
                              elapsed >= args.trial_timeout and not eligible):
                            outcome, extra = attempt_rollback(root, trial, args.restart_script)
                            state["trial_result"] = outcome
                            state["rollback_details"] = extra
                            if outcome == "rolled_back":
                                trial = None
                                trial_verified = False
                                state["trial"] = None
                                state["trial_healthy_samples"] = 0
                            elif outcome in ("deferred_busy", "deferred_unknown", "deferred_lock"):
                                trial["rollback_requested"] = True
                                marker_write(root, trial)
                                state["trial"] = trial.get("current")
                            else:
                                trial = None
                                trial_verified = False
                                state["trial"] = None
                        elif elapsed is not None and elapsed >= args.trial_timeout:
                            # Infrastructure is healthy; only expected-offline
                            # printers keep healthy=false.  Wait for a normal
                            # trial sample to commit instead of rolling back.
                            state["trial_result"] = "deferred_expected_offline"
            else:
                state["trial"] = None
                state["trial_healthy_samples"] = 0

            retry_restart_pending(root, state)

            state["sampling"] = {
                "configured_interval_s": args.interval,
                "sample_count": state["sample_count"],
                "min_interval_s": None if interval_min is None else round(interval_min, 3),
                "max_interval_s": None if interval_max is None else round(interval_max, 3),
                "mean_interval_s": None if not interval_count else round(interval_total / interval_count, 3),
            }
            write_state(state_path, state)
            print(json.dumps({
                "sample": state["sample_count"],
                "current": state["current"],
                "healthy": healthy,
                "trial": state["trial"],
                "trial_result": state["trial_result"],
                "busy_slots": details.get("busy_slots"),
                "unknown_slots": details.get("unknown_slots"),
                "failure_streak": failure_streak,
            }, sort_keys=True), flush=True)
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
