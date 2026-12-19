#!/bin/bash
set +e
CAN="/root/c2/can-site"
cp -a "/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/proto/site/python-can/." "$CAN/" 2>/dev/null || true
echo "== can/__init__.py =="; sed -n '1,140p' "$CAN/can/__init__.py"
echo "== verbose import last lines =="
PYTHONPATH="$CAN" timeout 30 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B -v -c "import can" > /tmp/c3-can-import-v.log 2>&1
echo "rc=$?"
tail -40 /tmp/c3-can-import-v.log