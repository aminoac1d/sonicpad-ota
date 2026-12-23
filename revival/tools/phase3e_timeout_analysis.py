#!/usr/bin/env python3
"""Summarize the isolated RC2 slot-2 Moonraker timeout with host context.

Reads the preserved raw stability run and host-event extract; writes a small
sanitized analysis JSON. Offline only; never touches a device or services.
"""
import argparse
import json
from pathlib import Path
import time

DEFAULT_RAW = Path(r"H:\Ai projects\SonicPad\artifacts\phase3c\private\rc2\rc2-stability.json")
HERE = Path(__file__).resolve().parent
DEFAULT_HOST = HERE.parent / "artifacts/phase3e/moonraker-timeout-host-events.json"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    ap.add_argument("--host-events", type=Path, default=DEFAULT_HOST)
    ap.add_argument("--out", type=Path,
                    default=HERE.parent / "artifacts/phase3e/moonraker-timeout-analysis.json")
    args = ap.parse_args()
    raw = json.loads(args.raw.read_text())
    samples = raw.get("samples", [])
    host = json.loads(args.host_events.read_text()) if args.host_events.is_file() else {}
    error_samples = []
    for i, s in enumerate(samples):
        for slot in s.get("slots", []):
            if not slot.get("ok"):
                error_samples.append({
                    "sample_index": i + 1, "time_utc": s.get("time"),
                    "slot": slot.get("slot"), "port": slot.get("port"),
                    "error": slot.get("error"),
                })
    event = next((s for s in samples if any(not x.get("ok") for x in s.get("slots", []))), None)
    context = []
    if event is not None:
        i = samples.index(event)
        for j in range(max(0, i - 2), min(len(samples), i + 3)):
            s = samples[j]
            ch = s.get("children", {})
            a = ch.get("moon_slot2", {})
            b = ch.get("klippy_slot2", {})
            context.append({
                "sample_index": j + 1, "time_utc": s.get("time"),
                "slot_results": [{"slot": x.get("slot"), "ok": x.get("ok"),
                                  "error": x.get("error")} for x in s.get("slots", [])],
                "api_errors": s.get("api_errors"),
                "moon_slot2": {"alive": a.get("alive"), "cpu_s": a.get("cpu_s"),
                               "rss_bytes": a.get("rss_bytes")},
                "klippy_slot2": {"alive": b.get("alive"), "cpu_s": b.get("cpu_s"),
                                 "rss_bytes": b.get("rss_bytes")},
                "websocket_slots_ok": sum(1 for x in s.get("websocket", []) if x.get("ok")),
            })
    journal = host.get("wsl_journal", {})
    output = {
        "schema": "sonicpad-phase3e-moonraker-timeout-analysis/1",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "scope": "offline analysis of preserved RC2 two-hour lab evidence; no device access",
        "run_window_utc": host.get("run_window_utc"),
        "sample_summary": {
            "total_samples": len(samples),
            "clean_samples": sum(1 for s in samples if not s.get("api_errors") and all(x.get("ok") for x in s.get("slots", []))),
            "error_events": error_samples,
        },
        "event": {
            "time_utc": event.get("time") if event else None,
            "failed_request": error_samples[0] if error_samples else None,
            "client_timeout_seconds": 3.0,
            "all_children_alive_at_event": all(
                c.get("alive") for c in (event or {}).get("children", {}).values()),
            "children_alive_at_event": {k: bool(v.get("alive")) for k, v in (event or {}).get("children", {}).items()},
            "websocket_handshakes_ok_at_event": all(x.get("ok") for x in (event or {}).get("websocket", [])),
            "context": context,
        },
        "host_context": {
            "memory_pressure_minutes_in_run_window": journal.get("memory_pressure_minutes_in_run_window", []),
            "page_allocation_failures_in_run_window": [
                {"time_utc": x.get("time_utc"), "order": x.get("order"),
                 "process": x.get("process"), "workqueue": x.get("workqueue")}
                for x in journal.get("page_allocation_failures_in_run_window", [])],
            "oom_events_in_run_window": journal.get("oom_events_in_run_window", []),
            "windows_events_concurrent": [
                {"time_utc": x.get("time_utc"), "provider": x.get("provider"),
                 "id": x.get("id"), "summary": str(x.get("reason") or x.get("message", ""))[:180]}
                for x in host.get("windows_event_log", {}).get("system_events_0740_0754_local", []) + 
                         host.get("windows_event_log", {}).get("ntfs_operational_events_0740_0754_local", [])],
        },
        "conclusion": {
            "classification": "host/guest scheduling stall under memory pressure; not proven to be a Moonraker defect",
            "evidence": [
                "exactly one 3-second client-side HTTP timeout (slot 2) in 240 samples; all other 239 samples clean",
                "all children alive at the event; next sample 30 s later healthy; all four WebSocket handshakes succeeded at the event sample",
                "WSL journal shows memory pressure notifications throughout 06:45-06:51Z, with an order-7 page allocation failure at 06:46:22Z and again at 06:51:18Z; no OOM kill in the run window",
                "host page-allocation failures and pressure precede and bracket the event; Windows Volsnap/ NTFS surprise-removal events at 06:46:51Z are concurrent but not established as trigger",
            ],
            "uncertainty": "No per-process Moonraker/Klipper logs or per-request microsecond timestamps from this exact 2-hour run were available in the preserved copy; a simultaneous Moonraker-side stall cannot be completely excluded. However, the failure is a 3-second client timeout in one sample, not a crash, version mismatch, or persistent service failure.",
            "postmortem_action": "Do not hide or auto-retry the raw timeout in the main result. For RC3 acceptance, run stability on a quiet host (avoid WSL memory pressure) or record a separately labelled read-only retry classification; per-request timings >3 s should be logged.",
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("wrote", args.out, "events", len(error_samples), "samples", len(samples))


if __name__ == "__main__":
    main()
