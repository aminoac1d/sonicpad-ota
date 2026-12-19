#!/bin/bash
set -e
K=/root/c2/src/klipper-0.14.0
PY=/root/c2/python/bin/python3.12
SITE="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/klipper"
cd "$K"
if [ -f /root/c2/klippy.pid ]; then kill $(cat /root/c2/klippy.pid) 2>/dev/null || true; sleep 2; fi
pkill -f "klippy.py test/klippy/linuxtest.cfg" 2>/dev/null || true
cat > /root/c2/runtime/config/printer-sim.cfg <<'EOF'
[mcu]
serial: /tmp/klipper_host_mcu

[printer]
kinematics: none
max_velocity: 300
max_accel: 3000
EOF
rm -f /tmp/klippy_uds /root/c2/klipper-live.log /root/c2/klipper-live.out
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$SITE" nohup qemu-aarch64 -L /root/sp_rootfs "$PY" klippy/klippy.py /root/c2/runtime/config/printer-sim.cfg -o /root/c2/klipper-live.out -d /root/c2/src/klipper-0.14.0/out/klipper.dict -a /tmp/klippy_uds -I /tmp/klippy_input -l /root/c2/klipper-live.log > /root/c2/klipper-live.stdout 2>&1 &
echo $! > /root/c2/klippy.pid
for i in $(seq 1 30); do [ -S /tmp/klippy_uds ] && break; sleep 1; done
sleep 3
echo "pid $(cat /root/c2/klippy.pid) socket=$([ -S /tmp/klippy_uds ] && echo yes || echo no)"
grep -nE "Printer is ready|API server|Traceback|ERROR|error|Configured MCU|exiting" /root/c2/klipper-live.log | head -20
tail -8 /root/c2/klipper-live.log