#!/bin/bash
K=/root/c2/src/klipper-0.14.0
echo "== python-can imports =="; grep -RIn --include='*.py' -E "^import can|^from can|import can$" "$K/klippy" | head -30
echo "== Klipper serialhdl can use =="; grep -n -B3 -A8 "canbus\|import can" "$K/klippy/serialhdl.py" | head -80