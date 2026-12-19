#!/bin/bash
set +e
echo "== kernel49 tree =="; ls -la /root/c2/kernel49 | head
find /root/c2/kernel49 -maxdepth 3 -type f | head -30
echo "== deb file listing modules? =="; dpkg-deb -c /root/c2/dl/linux-image-4.9.0-13-arm64_4.9.228-1_arm64.deb 2>/dev/null | grep -E "virtio.*rng|/modules/|config" | head -20