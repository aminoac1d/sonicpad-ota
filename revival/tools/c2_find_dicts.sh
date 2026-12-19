#!/bin/bash
K=/root/c2/src/klipper-0.14.0
echo "== dict files =="; find "$K/test" -name "*.dict" -o -name "*.bin" | head -30
echo "== test/klippy dirs =="; find "$K/test/klippy" -maxdepth 2 -type d | head -30
echo "== linuxprocess.dict? =="; find "$K" -name "linuxprocess.dict" -o -name "*.dict" | head -30
echo "== scripts/test_klippy docs/usage =="; grep -RIn "test_klippy" "$K" | head -20
echo "== README build firmware / simulator =="; grep -RIn "simulator" "$K/README.md" "$K/docs/Code_Overview.md" "$K/docs/Debugging.md" | head -30