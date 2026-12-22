#!/usr/bin/env python3
"""Summarize a phase3d_lab stability JSON into sanitized evidence."""
import json
import statistics
import sys
from pathlib import Path


def rss_kb(value):
    return round(value / 1024.0, 1)


def main(argv):
    src = Path(argv[1])
    out = Path(argv[2])
    csv_path = Path(argv[3]) if len(argv) > 3 else None
    data = json.loads(src.read_text())
    samples = data.get("samples", [])
    if not samples:
        print("no samples")
        return 2
    names = sorted(set(n for s in samples for n in s.get("children", {})))
    first, last = samples[0], samples[-1]
    duration = (last["monotonic"] - first["monotonic"]) if len(samples) > 1 else 0.0
    per_process = {}
    for name in names:
        rss = [s["children"].get(name, {}).get("rss_bytes", 0) / 1048576.0
               for s in samples if s["children"].get(name, {}).get("alive")]
        cpu = [s["children"].get(name, {}).get("cpu_s", 0) for s in samples
               if s["children"].get(name, {}).get("alive")]
        if rss:
            per_process[name] = {
                "alive_samples": len(rss),
                "rss_mb_min": round(min(rss), 2), "rss_mb_max": round(max(rss), 2),
                "rss_mb_mean": round(statistics.mean(rss), 2),
                "rss_mb_last": round(rss[-1], 2),
                "rss_growth_mb": round(rss[-1] - rss[0], 2),
                "rss_min_to_max_mb": round(max(rss) - min(rss), 2),
                "cpu_s_last": round(cpu[-1], 3) if cpu else None,
            }
    slot_ok = {}
    for slot in range(1, 5):
        values = [next((x for x in s["slots"] if x["slot"] == slot), {}) for s in samples]
        slot_ok[str(slot)] = {
            "samples": len(values),
            "ok_samples": sum(1 for v in values if v.get("ok")),
            "versions": sorted(set(str(v.get("moonraker_version")) for v in values)),
            "states": sorted(set(str(v.get("klippy_state")) for v in values)),
            "print_states": sorted(set(str(v.get("print_state")) for v in values)),
        }
    websocket_ok = [sum(1 for w in s.get("websocket", []) if w.get("ok")) for s in samples]
    api_errors = [s.get("api_errors", 0) for s in samples]
    exits = {}
    for s in samples:
        for n, c in s.get("children", {}).items():
            if not c.get("alive", True):
                exits.setdefault(n, []).append(s.get("time"))
    import datetime
    def epoch(value):
        try:
            return datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=datetime.timezone.utc).timestamp()
        except Exception:
            return None
    started_epoch, finished_epoch = epoch(data.get("started")), epoch(data.get("finished"))
    wall = (finished_epoch - started_epoch) if started_epoch and finished_epoch else None
    clean = [s for s in samples if not s.get("api_errors")]
    summary = {
        "schema": "sonicpad-phase3d-stability-summary/1",
        "source_schema": data.get("schema"),
        "sample_count": len(samples),
        "duration_seconds": round(duration, 1),
        "wall_duration_seconds": wall,
        "clean_samples": len(clean),
        "clean_sample_ratio": round(len(clean) / float(len(samples)), 5),
        "isolated_api_timeouts": sum(1 for s in samples if s.get("api_errors")),
        "service_stable": (not exits and not any(x < 4 for x in websocket_ok)
                           and len(clean) >= len(samples) - 1),
        "interval_seconds": round(duration / max(1, len(samples) - 1), 2) if len(samples) > 1 else None,
        "started": data.get("started"), "finished": data.get("finished"),
        "samples_with_api_errors": sum(1 for x in api_errors if x),
        "total_api_error_samples": sum(api_errors),
        "websocket_slots_ok_min": min(websocket_ok),
        "websocket_slots_ok_max": max(websocket_ok),
        "samples_with_ws_failures": sum(1 for x in websocket_ok if x < 4),
        "child_exits": exits,
        "slots": slot_ok,
        "processes": per_process,
        "disk": {
            "free_bytes_start": first.get("disk", {}).get("free_bytes"),
            "free_bytes_end": last.get("disk", {}).get("free_bytes"),
            "free_bytes_min": min(s.get("disk", {}).get("free_bytes", 0) for s in samples),
            "printer_logs_bytes_start": first.get("disk", {}).get("printer_logs_bytes"),
            "printer_logs_bytes_end": last.get("disk", {}).get("printer_logs_bytes"),
        },
        "ok": data.get("ok"),
        "error": data.get("error"),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if csv_path:
        with csv_path.open("w", encoding="utf-8") as f:
            cols = ["time", "monotonic", "api_errors", "ws_ok"]
            for n in names:
                cols += [n + "_rss_mb", n + "_cpu_s"]
            cols += ["disk_free_mb", "printer_logs_bytes"]
            f.write(",".join(cols) + "\n")
            for s in samples:
                row = [s.get("time"), s.get("monotonic"), s.get("api_errors", 0),
                       sum(1 for w in s.get("websocket", []) if w.get("ok"))]
                for n in names:
                    c = s.get("children", {}).get(n, {})
                    row += [round(c.get("rss_bytes", 0) / 1048576.0, 2) if c.get("alive") else "",
                            c.get("cpu_s", "")]
                row += [round(s.get("disk", {}).get("free_bytes", 0) / 1048576.0, 1),
                        s.get("disk", {}).get("printer_logs_bytes", "")]
                f.write(",".join(str(x) for x in row) + "\n")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
