#!/bin/bash
set +e
cp "/mnt/h/Ai projects/SonicPad/tools/c3_syscall_probe.py" /root/c2/c3_syscall_probe.py
timeout 60 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B /root/c2/c3_syscall_probe.py 2>&1
echo "rc=$?"