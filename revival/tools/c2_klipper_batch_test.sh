#!/bin/bash
set +e
K=/root/c2/src/klipper-0.14.0
PY=/root/c2/python/bin/python3.12
SITE="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/klipper"
cd "$K"
cat > /root/c2/test.gcode <<'EOF'
GET_POSITION
M114
STATUS
HELP
G4 P100
EOF
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$SITE" timeout 120 qemu-aarch64 -L /root/sp_rootfs "$PY" klippy/klippy.py config/example-cartesian.cfg -i /root/c2/test.gcode -o /root/c2/klipper-debug.out -d /root/c2/src/klipper-0.14.0/out/klipper.dict -l /root/c2/klipper-batch.log -v 2>&1 | tail -30
echo "rc=${PIPESTATUS[0]}"
echo "== log tail =="; tail -30 /root/c2/klipper-batch.log