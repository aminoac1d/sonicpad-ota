#!/bin/bash
K=/root/c2/src/klipper-0.14.0
echo "== serialhdl connect_file / debug =="; sed -n '180,260p' "$K/klippy/serialhdl.py"
echo "== mcu debug mode =="; sed -n '830,900p' "$K/klippy/mcu.py"
echo "== klippy startargs/dictionary/API =="; sed -n '250,330p' "$K/klippy/klippy.py"
echo "== test data dict files =="; find "$K/test" -name "*.dict" | head -20
echo "== test runner docs (Debugging line 1-40) =="; sed -n '1,60p' "$K/docs/Debugging.md"