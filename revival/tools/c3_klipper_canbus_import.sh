#!/bin/bash
set +e
K=/root/c2/src/klipper-0.14.0
grep -RIn "python-can\|import can\|from can\|can\." "$K/klippy/extras/canbus.py" "$K/klippy" | head -30
SITE=/root/c2/initramfs49-full/opt/sonicpad-runtime/site/klipper
CAN=/root/c2/can-site
PYTHONPATH="$SITE:$CAN" timeout 120 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B -c "import sys; sys.path.insert(0, '$K/klippy'); import can; import extras.canbus; print('klipper canbus import OK')" 2>&1 | tail -10
echo "rc=$?"