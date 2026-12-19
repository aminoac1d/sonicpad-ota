#!/bin/bash
set -e
cd /root/c2/dl
DEB=linux-image-4.9.0-13-arm64_4.9.228-1_arm64.deb
if [ ! -f "$DEB" ]; then
  curl -fsSL --max-time 600 -o "$DEB" "https://archive.debian.org/debian/pool/main/l/linux/$DEB"
  echo "downloaded $DEB"
fi
ls -lh "$DEB"
sha256sum "$DEB"
if [ ! -f /root/c2/kernel49/boot/vmlinuz-4.9.0-13-arm64 ]; then
  dpkg-deb -x "$DEB" /root/c2/kernel49
fi
ls -lh /root/c2/kernel49/boot/vmlinuz-4.9.0-13-arm64
file /root/c2/kernel49/boot/vmlinuz-4.9.0-13-arm64
ls /root/c2/kernel49/lib/modules | head
du -sh /root/c2/kernel49