#!/bin/bash
K=/root/c2/src/klipper-0.14.0
echo "== klippy.py CLI options =="; grep -n -A80 "optparse\|add_option\|OptionParser" "$K/klippy/klippy.py" | head -120
echo "== dictionary usage =="; grep -RIn --exclude-dir=.git -E "dictionary|dict_" "$K/klippy" | head -60
echo "== simulator main.c =="; sed -n '1,180p' "$K/src/simulator/main.c"
echo "== simulator serial.c =="; sed -n '1,160p' "$K/src/simulator/serial.c"