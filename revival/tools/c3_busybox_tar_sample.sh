#!/bin/bash
set -u
B=/root/c2/c3-runtime-bundle.tar.gz
qemu-aarch64 -L /root/sp_rootfs /root/sp_rootfs/bin/busybox tar -tvzf "$B" 2>&1 | head -5
echo "rc=${PIPESTATUS[0]}"