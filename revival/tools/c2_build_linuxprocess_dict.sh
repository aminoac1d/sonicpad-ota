#!/bin/bash
set -e
K=/root/c2/src/klipper-0.14.0
cd "$K"
cp test/configs/linuxprocess.config .config
make olddefconfig > /tmp/c2-klipper-olddef2.log 2>&1
make -j2 > /tmp/c2-klipper-build2.log 2>&1
ls -lh out/klipper.dict out/klipper.elf
file out/klipper.elf
echo "== dictionary ADC constant =="; strings out/klipper.dict | grep -E "ADC_MAX|MACH|CLOCK_FREQ" | head -20