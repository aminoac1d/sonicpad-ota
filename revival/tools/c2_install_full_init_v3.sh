#!/bin/bash
set -e
I=/root/c2/initramfs49-full
cp "/mnt/h/Ai projects/SonicPad/tools/c2_full_init_v3.sh" "$I/init"
chmod +x "$I/init"
for app in tail head grep free; do ln -sf busybox "$I/bin/$app"; done
cd "$I"
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full.cpio.gz
ls -lh /root/c2/initramfs49-full.cpio.gz