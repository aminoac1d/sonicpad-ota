#!/bin/bash
cd /root/c2/dl
echo "== files =="; ls -lh *.tar.gz
echo "== sha256 =="; sha256sum *.tar.gz
echo "== toolchain =="; for t in gcc-aarch64-linux-gnu aarch64-linux-gnu-gcc aarch64-linux-gnu-gcc-13 python3 docker; do printf "%-28s %s\n" "$t" "$(command -v $t || echo MISSING)"; done
echo "== qemu =="; for t in qemu-aarch64 qemu-aarch64-static qemu-system-aarch64 qemu-system-arm; do printf "%-28s %s\n" "$t" "$(command -v $t || echo MISSING)"; done