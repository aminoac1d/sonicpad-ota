#!/bin/bash
set -e
cp "/mnt/h/Ai projects/SonicPad/tools/c2_full_init_new.sh" /root/c2/initramfs49-full/init
chmod +x /root/c2/initramfs49-full/init
cd /root/c2/initramfs49-full
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full.cpio.gz
ls -lh /root/c2/initramfs49-full.cpio.gz