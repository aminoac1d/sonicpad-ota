#!/bin/bash
set +e
K=/root/c2/src/klipper-0.14.0
PY=/root/c2/python/bin/python3.12
SITE="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/klipper"
cd "$K"
printf 'G4 P1000\n' > /root/c2/test-linux.gcode
rm -f /root/c2/klipper-linux.log /root/c2/klipper-linux.out
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$SITE" timeout 120 qemu-aarch64 -L /root/sp_rootfs "$PY" klippy/klippy.py test/klippy/linuxtest.cfg -i /root/c2/test-linux.gcode -o /root/c2/klipper-linux.out -d /root/c2/src/klipper-0.14.0/out/klipper.dict -l /root/c2/klipper-linux.log -v > /root/c2/klipper-linux.stdout 2>&1
echo "rc=$?"
echo "== key =="; grep -nE "Printer is ready|Traceback|ERROR|error|Config error|Protocol error|Unknown|mcu 'mcu'" /root/c2/klipper-linux.log | head -50
echo "== tail =="; tail -20 /root/c2/klipper-linux.log