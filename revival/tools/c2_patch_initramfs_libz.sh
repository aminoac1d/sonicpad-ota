#!/bin/bash
set -e
I=/root/c2/initramfs49-full
mkdir -p "$I/usr/lib"
cp -L /root/sp_rootfs/usr/lib/libz.so.1 "$I/usr/lib/libz.so.1"
cd "$I"
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full.cpio.gz
ls -lh /root/c2/initramfs49-full.cpio.gz