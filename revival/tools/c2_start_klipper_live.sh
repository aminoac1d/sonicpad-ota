#!/bin/bash
set -e
K=/root/c2/src/klipper-0.14.0
PY=/root/c2/python/bin/python3.12
SITE="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/klipper"
cd "$K"
# stop any previous live klipper
if [ -f /root/c2/klippy.pid ]; then kill $(cat /root/c2/klippy.pid) 2>/dev/null || true; sleep 1; fi
rm -f /tmp/klippy_uds /root/c2/klipper-live.log /root/c2/klipper-live.out
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$SITE" nohup qemu-aarch64 -L /root/sp_rootfs "$PY" klippy/klippy.py test/klippy/linuxtest.cfg -o /root/c2/klipper-live.out -d /root/c2/src/klipper-0.14.0/out/klipper.dict -a /tmp/klippy_uds -I /tmp/klippy_input -l /root/c2/klipper-live.log > /root/c2/klipper-live.stdout 2>&1 &
echo $! > /root/c2/klippy.pid
for i in $(seq 1 30); do [ -S /tmp/klippy_uds ] && break; sleep 1; done
echo "pid $(cat /root/c2/klippy.pid) socket=$([ -S /tmp/klippy_uds ] && echo yes || echo no)"
echo "== log tail =="; tail -20 /root/c2/klipper-live.log 2>/dev/null