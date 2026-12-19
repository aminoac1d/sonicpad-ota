#!/bin/bash
K=/root/c2/src/klipper-0.14.0
echo "== test_klippy.py head =="; sed -n '1,220p' "$K/scripts/test_klippy.py"
echo "== linuxtest.cfg =="; cat "$K/test/klippy/linuxtest.cfg"
echo "== Debugging simulator docs =="; grep -n -A30 -B5 "simulator" "$K/docs/Debugging.md" | head -100