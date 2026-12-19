#!/bin/bash
K=/root/c2/src/klipper-0.14.0
sed -n '255,340p' "$K/klippy/chelper/__init__.py"
echo "== pyhelper includes =="; head -30 "$K/klippy/chelper/pyhelper.c"