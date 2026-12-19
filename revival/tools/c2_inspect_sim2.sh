#!/bin/bash
K=/root/c2/src/klipper-0.14.0
echo "== test-related scripts =="; find "$K" -maxdepth 3 -iname "*test*" -type f | head -40
echo "== references to simulator build =="; grep -RIn --exclude-dir=.git -E "CONFIG_MACH_SIMU|hostsimulator|klipper.elf|simulator" "$K/Makefile" "$K/scripts" "$K/test" "$K/src/simulator" 2>/dev/null | head -100
echo "== Makefile targets =="; grep -nE "^[a-zA-Z0-9_.-]+:" "$K/Makefile" | head -40
echo "== klippy test doc =="; grep -RIn "test_klippy\|klippy.test\|simulator" "$K/docs" "$K/README.md" 2>/dev/null | head -50
echo "== test klippy dir py files =="; find "$K/test/klippy" -maxdepth 1 -type f -name "*.py" -o -name "*.sh" | head -30