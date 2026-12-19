#!/bin/bash
set -e
mkdir -p /root/c2/src /root/c2/dl
cd /root/c2/dl
# Python 3.12.16 standalone
URL="https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-aarch64-unknown-linux-gnu-install_only.tar.gz"
if [ ! -f cpython-3.12.16-aarch64-unknown-linux-gnu-install_only.tar.gz ]; then
  curl -fL --retry 3 --max-time 600 -o cpython-3.12.16-aarch64-unknown-linux-gnu-install_only.tar.gz "$URL"
fi
# Klipper v0.14.0
if [ ! -f klipper-v0.14.0.tar.gz ]; then
  curl -fL --retry 3 --max-time 600 -o klipper-v0.14.0.tar.gz "https://github.com/Klipper3d/klipper/archive/refs/tags/v0.14.0.tar.gz"
fi
# Moonraker v0.11.0
if [ ! -f moonraker-v0.11.0.tar.gz ]; then
  curl -fL --retry 3 --max-time 600 -o moonraker-v0.11.0.tar.gz "https://github.com/Arksine/moonraker/archive/refs/tags/v0.11.0.tar.gz"
fi
sha256sum *.tar.gz
echo "== toolchain =="
for t in gcc-aarch64-linux-gnu aarch64-linux-gnu-gcc aarch64-linux-gnu-gcc-13 python3 docker; do printf "%-28s %s\n" "$t" "$(command -v $t || echo MISSING)"; done
echo "== qemu =="
for t in qemu-aarch64 qemu-aarch64-static qemu-system-aarch64 qemu-system-arm; do printf "%-28s %s\n" "$t" "$(command -v $t || echo MISSING)"; done