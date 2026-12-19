#!/bin/bash
set -e
export DEBIAN_FRONTEND=noninteractive
if ! command -v qemu-system-aarch64 >/dev/null; then
  apt-get update -qq >/tmp/c2-apt.log 2>&1
  apt-get install -y -qq qemu-system-arm >/tmp/c2-apt2.log 2>&1
fi
command -v qemu-system-aarch64
qemu-system-aarch64 --version | head -1
mkdir -p /root/c2/dl
cd /root/c2/dl
if [ ! -s stretch-arm64-Packages.gz ]; then
  curl -fsSL --max-time 180 -o stretch-arm64-Packages.gz https://archive.debian.org/debian/dists/stretch/main/binary-arm64/Packages.gz || true
fi
ls -lh stretch-arm64-Packages.gz
if [ -s stretch-arm64-Packages.gz ]; then
  gzip -dc stretch-arm64-Packages.gz | grep -A12 -E "^Package: linux-image-4\.9\.0-[0-9]+-arm64$" | grep -E "^(Package|Version|Filename|Size|Depends):" | head -80
fi