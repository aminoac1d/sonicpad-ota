#!/bin/bash
set +e
mkdir -p /root/sp_rootfs/opt/c3-clock
cp /root/c2/clockres_bug.so /root/sp_rootfs/opt/c3-clock/clockres_bug.so
PY=/root/c2/python/bin/python3.12
A=/root/c2/c3_asyncio_clock_test.py
G=/root/c2/clock-guard
echo "== clean baseline no preload =="
timeout 60 qemu-aarch64 -L /root/sp_rootfs "$PY" -B "$A" 2>&1; echo "rc=$?"
echo "== clean shim only, guest preload =="
env -u LD_PRELOAD timeout 60 qemu-aarch64 -L /root/sp_rootfs -E LD_PRELOAD=/opt/c3-clock/clockres_bug.so "$PY" -B -c "import time; print(time.get_clock_info('monotonic'))" 2>&1; echo "rc=$?"
env -u LD_PRELOAD timeout 60 qemu-aarch64 -L /root/sp_rootfs -E LD_PRELOAD=/opt/c3-clock/clockres_bug.so "$PY" -B "$A" 2>&1; echo "rc=$?"
echo "== clean shim + guard =="
env -u LD_PRELOAD PYTHONPATH="$G" timeout 60 qemu-aarch64 -L /root/sp_rootfs -E LD_PRELOAD=/opt/c3-clock/clockres_bug.so "$PY" -B -c "import time; print(time.get_clock_info('monotonic'))" 2>&1; echo "rc=$?"
env -u LD_PRELOAD PYTHONPATH="$G" timeout 60 qemu-aarch64 -L /root/sp_rootfs -E LD_PRELOAD=/opt/c3-clock/clockres_bug.so "$PY" -B "$A" 2>&1; echo "rc=$?"
echo "== normal guard only =="
env -u LD_PRELOAD PYTHONPATH="$G" timeout 60 qemu-aarch64 -L /root/sp_rootfs "$PY" -B "$A" 2>&1; echo "rc=$?"