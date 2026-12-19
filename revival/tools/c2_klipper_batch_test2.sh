#!/bin/bash
set +e
K=/root/c2/src/klipper-0.14.0
PY=/root/c2/python/bin/python3.12
SITE="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/klipper"
cd "$K"
rm -f /root/c2/klipper-batch2.log /root/c2/klipper-debug2.out
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$SITE" timeout 120 qemu-aarch64 -L /root/sp_rootfs "$PY" klippy/klippy.py config/example-cartesian.cfg -i /root/c2/test.gcode -o /root/c2/klipper-debug2.out -d /root/c2/src/klipper-0.14.0/out/klipper.dict -l /root/c2/klipper-batch2.log -v > /root/c2/klipper-batch2.stdout 2>&1
echo "rc=$?"
echo "== log key =="; grep -nE "Traceback|ERROR|error|Message|Printer is ready|Unknown|Option|error" /root/c2/klipper-batch2.log | head -40
echo "== log tail =="; tail -20 /root/c2/klipper-batch2.log
echo "== stdout tail =="; tail -10 /root/c2/klipper-batch2.stdout