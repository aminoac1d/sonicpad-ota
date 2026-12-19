#!/bin/bash
K=/root/c2/src/klipper-0.14.0
echo "== chelper load/build logic =="
grep -n "def \|ffi\.\|verify\|dlopen\|CDLL\|c_helper\|GCC\|Makefile\|compile" "$K/klippy/chelper/__init__.py" | tail -80
echo "== top-level Makefile c_helper =="
grep -n -A6 -B2 "chelper\|c_helper" "$K/Makefile" | head -60
echo "== test dirs =="
find "$K/test" -maxdepth 3 -type f | head -50
echo "== simulator/mock searches =="
grep -RIn --exclude-dir=.git -E "simulat|fake_mcu|mock_mcu|dummy_mcu|virtual_mcu|test_mcu|mcu_sim" "$K/klippy" "$K/test" 2>/dev/null | head -80
echo "== klipper version =="
head -20 "$K/klippy/klippy.py"; grep -RIn "__version__\|VERSION" "$K/klippy"/*.py | head -10