#!/bin/bash
set -e
I=/root/c2/initramfs49-full
# Provide a stable Moonraker instance UUID; avoid os.urandom() during early VM
# startup before the initramfs CRNG is seeded (offline QEMU has no RNG source).
printf 'c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2\n' > "$I/opt/sonicpad-runtime/moonraker-data/.moonraker.uuid"
sed -i 's/^export PYTHONDONTWRITEBYTECODE=1$/export PYTHONDONTWRITEBYTECODE=1\nexport PYTHONHASHSEED=0/' "$I/init"
sed -i 's/^sleep 180$/sleep 90/' "$I/init"
grep -n "PYTHONHASHSEED\|sleep 90\|sleep 180" "$I/init" | head
cd "$I"
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full.cpio.gz
ls -lh /root/c2/initramfs49-full.cpio.gz