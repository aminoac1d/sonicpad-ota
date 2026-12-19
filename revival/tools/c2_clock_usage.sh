#!/bin/bash
echo "== Python 3.12 stdlib get_clock_info/clock_getres usage =="
grep -RIn "get_clock_info\|clock_getres" /root/c2/python/lib/python3.12 2>/dev/null | head -60
echo "== Moonraker usage =="
grep -RIn "get_clock_info\|clock_getres\|clock_gettime" /root/c2/src/moonraker-0.11.0/moonraker 2>/dev/null | head -40
echo "== Klipper usage =="
grep -RIn "get_clock_info\|clock_getres\|monotonic" /root/c2/src/klipper-0.14.0/klippy | head -60