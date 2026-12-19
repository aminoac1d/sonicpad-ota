#!/usr/bin/env python3
"""Summarize docker stats CSV samples from the Phase 0C-3 two-hour run.

The monitor emitted one timestamp followed by a pipe-delimited docker stats
row; accept both that layout and conventional comma-separated CSV.
"""
import csv
import json
import re
import sys
from collections import defaultdict
from statistics import mean, median

path = sys.argv[1] if len(sys.argv) > 1 else "run2h-resource-monitor.csv"
rows = defaultdict(list)

def add(timestamp, row):
    container = row.get("container")
    if not container:
        return
    rows[container].append(row)

with open(path, newline="", encoding="utf-8-sig") as f:
    lines = [ln.rstrip("\r\n") for ln in f if ln.strip()]
if lines:
    # Monitor form: timestamp,sp-runtime|cpu|mem|... .
    if len(lines) > 1 and "|" in lines[1]:
        for ln in lines[1:]:
            ts, rest = ln.split(",", 1)
            parts = rest.split("|")
            if len(parts) >= 7:
                add(ts, {"container": parts[0], "cpu_percent": parts[1],
                         "mem_usage": parts[2], "mem_percent": parts[3],
                         "net_io": parts[4], "block_io": parts[5], "pids": parts[6]})
    # Correct CSV form.
    elif "," in lines[0] and "container" in lines[0] and "cpu_percent" in lines[0]:
        for row in csv.DictReader(lines):
            add(row.get("timestamp"), row)
    else:
        for ln in lines:
            parts = ln.split("|")
            if len(parts) >= 8:
                add(parts[0], {"container": parts[1], "cpu_percent": parts[2],
                               "mem_usage": parts[3], "mem_percent": parts[4],
                               "net_io": parts[5], "block_io": parts[6], "pids": parts[7]})

def pct(vals, p):
    if not vals:
        return None
    vals = sorted(vals)
    idx = min(len(vals) - 1, int(round((len(vals) - 1) * p)))
    return vals[idx]

def mib(s):
    m = re.match(r"([0-9.]+)\s*(KiB|MiB|GiB)\s*/", s or "")
    if not m:
        return None
    x = float(m.group(1))
    unit = m.group(2)
    return x / 1024 if unit == "KiB" else x * 1024 if unit == "GiB" else x

out = {}
for name, rs in sorted(rows.items()):
    cpu = [float(x["cpu_percent"].rstrip("%")) for x in rs if x.get("cpu_percent")]
    mem = [mib(x["mem_usage"]) for x in rs if x.get("mem_usage")]
    mem = [m for m in mem if m is not None]
    if not cpu or not mem:
        continue
    out[name] = {
        "samples": len(rs),
        "cpu_percent": {"mean": round(mean(cpu), 2), "median": round(median(cpu), 2),
                        "p95": round(pct(cpu, .95), 2), "max": round(max(cpu), 2)},
        "memory_mib": {"mean": round(mean(mem), 2), "median": round(median(mem), 2),
                       "max": round(max(mem), 2), "min": round(min(mem), 2)},
    }
print(json.dumps(out, indent=2))
