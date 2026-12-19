#!/bin/bash
set +e
K=/root/c2/src/klipper-0.14.0
SITE=/root/c2/initramfs49-full/opt/sonicpad-runtime/site/klipper
CAN=/root/c2/can-site
PYTHONPATH="$SITE:$CAN" timeout 120 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B -c "import sys; sys.path.insert(0, '$K/klippy'); import serialhdl, can; print('Klipper serialhdl + python-can import OK')" 2>&1 | tail -10
echo "rc=$?"