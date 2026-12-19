#!/bin/bash
set +e
cp "/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/clock/clockres_bug.so" /root/c2/clockres_bug.so
rm -rf /root/c2/clock-guard; mkdir -p /root/c2/clock-guard
cp "/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/clock/guard/sitecustomize.py" /root/c2/clock-guard/sitecustomize.py
cp "/mnt/h/Ai projects/SonicPad/tools/c3_asyncio_clock_test.py" /root/c2/c3_asyncio_clock_test.py
echo "== baseline (no shim) =="
timeout 60 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B /root/c2/c3_asyncio_clock_test.py 2>&1
echo "rc=$?"
echo "== shim, no guard =="
LD_PRELOAD=/root/c2/clockres_bug.so timeout 60 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B -c "import time; print(time.get_clock_info('monotonic'))" 2>&1
LD_PRELOAD=/root/c2/clockres_bug.so timeout 60 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B /root/c2/c3_asyncio_clock_test.py 2>&1
echo "rc=$?"
echo "== shim + guard =="
PYTHONPATH=/root/c2/clock-guard LD_PRELOAD=/root/c2/clockres_bug.so timeout 60 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B -c "import time; print(time.get_clock_info('monotonic'))" 2>&1
PYTHONPATH=/root/c2/clock-guard LD_PRELOAD=/root/c2/clockres_bug.so timeout 60 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B /root/c2/c3_asyncio_clock_test.py 2>&1
echo "rc=$?"