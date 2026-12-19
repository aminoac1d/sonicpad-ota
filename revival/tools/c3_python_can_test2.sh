#!/bin/bash
set +e
SITE="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/klipper"
CAN="/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/proto/site/python-can"
export PYTHONPATH="$SITE:$CAN"
export PYTHONUNBUFFERED=1
timeout 90 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B "/mnt/h/Ai projects/SonicPad/tools/c3_python_can_test.py" 2>&1
echo "rc=$?"