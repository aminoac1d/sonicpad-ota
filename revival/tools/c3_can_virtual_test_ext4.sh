#!/bin/bash
set +e
SITE=/root/c2/initramfs49-full/opt/sonicpad-runtime/site/klipper
CAN=/root/c2/can-site
cp "/mnt/h/Ai projects/SonicPad/tools/c3_python_can_test.py" /root/c2/c3_python_can_test.py
PYTHONPATH="$SITE:$CAN" timeout 180 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B /root/c2/c3_python_can_test.py 2>&1
echo "rc=$?"