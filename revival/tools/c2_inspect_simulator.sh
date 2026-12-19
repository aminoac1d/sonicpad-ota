#!/bin/bash
K=/root/c2/src/klipper-0.14.0
echo "== hostsimulator.config =="; cat "$K/test/configs/hostsimulator.config"
echo "== linuxtest.test =="; cat "$K/test/klippy/linuxtest.test"
echo "== simulator related files =="; grep -RIn --exclude-dir=.git -iE "simulator|hostsim" "$K/test" "$K/klippy" "$K/src" "$K/scripts" 2>/dev/null | head -80
echo "== test runner =="; ls "$K/test"; sed -n '1,120p' "$K/test/klippy/test_klippy.py" 2>/dev/null || ls "$K/test/klippy" | grep -E "py$|sh$|test" | head -30