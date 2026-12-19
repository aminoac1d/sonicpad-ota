#!/bin/bash
set -e
I=/root/c2/initramfs49-full/opt/sonicpad-runtime
PY=/root/c2/python/bin/python3.12
echo "== precompile runtime sources (host kernel/qemu user) =="
PYTHONDONTWRITEBYTECODE=1 qemu-aarch64 -L /root/sp_rootfs "$PY" -m compileall -q "$I/klipper" "$I/moonraker" 2>&1 | tail -5 || true
echo "pyc after:"; find "$I/klipper" "$I/moonraker" -name '*.pyc' | wc -l
# wait 120s in init for Moonraker
sed -i 's/^sleep 90$/sleep 120/' /root/c2/initramfs49-full/init
cd /root/c2/initramfs49-full
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full.cpio.gz
ls -lh /root/c2/initramfs49-full.cpio.gz