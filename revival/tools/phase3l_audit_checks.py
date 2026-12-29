#!/usr/bin/env python3
"""Phase 3L audit-only probes (no device writes, no fixes).

These probes exercise the *current* health/trial logic on disposable/offline
state to record the exact observed behaviour for the audit report.  They do
not modify the implementation.
"""
import importlib.util
import json
from pathlib import Path
import tempfile
import time
from unittest import mock

HERE = Path(__file__).resolve().parent
ASSET = HERE / "phase3_assets/usr/lib/sonicpad/health_supervisor.py"


def load_health():
    spec = importlib.util.spec_from_file_location("phase3l_health_supervisor", str(ASSET))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def offline_safety():
    return {
        "schema": "sonicpad-printer-state/1",
        "slots": [{
            "slot": 2, "configured": True, "service_enabled": True,
            "state": "idle", "klipper_error": True,
            "klipper_state": "error",
            "probe": {
                "reachable": True, "klippy_connected": True,
                "klippy_state": "error", "klipper_state": "error",
                "klipper_state_message": "mcu 'mcu': Unable to connect",
                "print_state": "standby", "print_stats_present": True,
            },
            "uds": "/tmp/klippy_uds2",
            "moonraker_cfg": "/mnt/UDISK/printer_config2/moonraker.conf",
        }],
        "configured_slots": [2], "unused_slots": [1, 3, 4],
        "busy_slots": [], "unknown_slots": [], "failed_slots": [],
        "safe_to_restart": True, "success": True,
    }


def probe_health(healthy_slot=True):
    hs = load_health()
    safety = offline_safety()
    if healthy_slot:
        safety["slots"][0]["state"] = "idle"
        safety["slots"][0]["klipper_error"] = False
        safety["slots"][0]["klipper_state"] = "ready"
        safety["slots"][0]["probe"].update({
            "klippy_state": "ready", "klipper_state": "ready",
            "klipper_state_message": "Printer is ready"})
    with tempfile.TemporaryDirectory(prefix="phase3l-health-") as tmp:
        root = Path(tmp) / "sonicpad"
        py = root / "releases/rc7/python/bin/python3.12"
        py.parent.mkdir(parents=True)
        py.write_bytes(b"")
        with mock.patch.object(hs, "current_name", return_value="rc7"), \
                mock.patch.object(hs.sc, "expected_versions", return_value={"fake": 1}), \
                mock.patch.object(hs.sc, "verify_all",
                                  return_value={"ok": True, "errors": [],
                                                "builder": True, "proxy": True}), \
                mock.patch.object(hs.ps, "inspect_all", return_value=safety), \
                mock.patch.object(hs, "service_fresh_count", return_value=1):
            healthy, details = hs.check_services(root)
    return {
        "healthy": healthy,
        "errors": details.get("errors"),
        "klipper_errors": details.get("klipper_errors"),
        "busy_slots": details.get("busy_slots"),
        "unknown_slots": details.get("unknown_slots"),
        "safe_to_restart_field": safety.get("safe_to_restart"),
    }


def probe_trial_rollback_with_offline_registered_printer():
    """Simulate the real health loop's timeout branch with an offline printer."""
    hs = load_health()
    calls = {"rollback_trial": 0, "restart": 0}
    with tempfile.TemporaryDirectory(prefix="phase3l-trial-") as tmp:
        root = Path(tmp) / "sonicpad"
        (root / "releases/rc7").mkdir(parents=True)
        (root / "current").symlink_to("releases/rc7")
        restart_script = Path(tmp) / "restart-ok.sh"
        restart_script.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        trial = {"current": "rc7", "started_utc": time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 120)),
            "healthy_samples": 0}

        def fake_rollback_trial(root_arg, allow_device=False):
            calls["rollback_trial"] += 1
            return {"rolled_back": True}

        with mock.patch.object(hs.ps, "inspect_all", return_value=offline_safety()), \
                mock.patch.object(hs.rel, "rollback_trial", side_effect=fake_rollback_trial), \
                mock.patch.object(hs.sc, "operation_lock") as lock:
            lock.return_value.__enter__.return_value = None
            lock.return_value.__exit__.return_value = False
            outcome, extra = hs.attempt_rollback(
                root, trial, restart_script=str(restart_script))
    return {
        "outcome": outcome,
        "rollback_trial_called": calls["rollback_trial"],
        "safety_busy_slots": extra.get("busy_slots"),
        "safety_unknown_slots": extra.get("unknown_slots"),
        "safety_slot_state": [s.get("state") for s in extra.get("slots", [])],
        "safety_klipper_error": [s.get("klipper_error") for s in extra.get("slots", [])],
        "interpretation": (
            "Offline probe of the current health_supervisor.py: an offline "
            "registered printer remains healthy=false (honest) but is "
            "classified expected-offline for trial/rollback purposes. "
            "Phase 3M changed attempt_rollback to return "
            "deferred_expected_offline without calling rollback_trial; "
            "Phase 3L baseline evidence recorded rolled_back."),
    }


def main():
    result = {
        "schema": "sonicpad-phase3l-audit-checks/1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "scope": "offline audit probes only; no live device access or writes",
        "health_with_registered_offline_printer": probe_health(healthy_slot=False),
        "health_with_all_configured_printers_ready": probe_health(healthy_slot=True),
        "trial_rollback_with_offline_registered_printer": (
            probe_trial_rollback_with_offline_registered_printer()),
    }
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
