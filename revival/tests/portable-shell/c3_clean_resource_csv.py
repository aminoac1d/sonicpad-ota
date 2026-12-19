#!/usr/bin/env python3
"""Convert the Phase 0C-3 docker-stats monitor capture into clean CSV."""
import csv
import sys

src = sys.argv[1] if len(sys.argv) > 1 else "run2h-resource-monitor.csv"
dst = sys.argv[2] if len(sys.argv) > 2 else "run2h-resource-monitor-clean.csv"
fields = ["timestamp", "container", "cpu_percent", "mem_usage", "mem_percent",
          "net_io", "block_io", "pids"]
with open(src, encoding="utf-8-sig") as f:
    lines = [ln.rstrip("\r\n") for ln in f if ln.strip()]
out = []
for ln in lines[1:]:
    if "," not in ln:
        continue
    ts, rest = ln.split(",", 1)
    if "|" in rest:
        parts = rest.split("|")
        if len(parts) >= 7:
            out.append(dict(zip(fields, [ts] + parts[:7])))
with open(dst, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(out)
print(f"wrote {len(out)} rows to {dst}")
