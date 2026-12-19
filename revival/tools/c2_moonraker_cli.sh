#!/bin/bash
M=/root/c2/src/moonraker-0.11.0
grep -n "add_option\|data_path\|-c\|-d\|-l" "$M/moonraker/moonraker.py" | head -60
echo "== main =="; sed -n '1,80p' "$M/moonraker/moonraker.py"