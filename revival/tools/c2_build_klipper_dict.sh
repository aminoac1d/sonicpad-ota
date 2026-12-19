#!/bin/bash
set -e
cd /root/c2/src/klipper-0.14.0
cp test/configs/hostsimulator.config .config
make olddefconfig > /tmp/c2-klipper-olddef.log 2>&1 || { tail -30 /tmp/c2-klipper-olddef.log; exit 1; }
make -j2 > /tmp/c2-klipper-build.log 2>&1 || { tail -40 /tmp/c2-klipper-build.log; exit 1; }
ls -lh out/klipper.dict out/klipper.elf
file out/klipper.elf