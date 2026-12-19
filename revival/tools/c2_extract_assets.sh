#!/bin/bash
set -e
cd /root/c2
tar xzf dl/cpython-3.12.16-aarch64-unknown-linux-gnu-install_only.tar.gz -C /root/c2
# typical layout: /root/c2/python
ls -la /root/c2 | head -20
ls -la /root/c2/python/bin /root/c2/python/lib 2>/dev/null | head -30
mkdir -p src
tar xzf dl/klipper-v0.14.0.tar.gz -C src
tar xzf dl/moonraker-v0.11.0.tar.gz -C src
ls -d src/*
echo "== python version via qemu with device glibc =="
qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -VV 2>&1 | head -5 || true
echo "== glibc symbol versions in python binary =="
readelf -V /root/c2/python/bin/python3.12 2>/dev/null | grep -E "Name: GLIBC_|Name: GLIBCXX" | sort -u | tail -20
echo "== interpreter =="
readelf -l /root/c2/python/bin/python3.12 2>/dev/null | grep -A1 interpreter || true
echo "== bundled libs =="
ls /root/c2/python/lib | head -30