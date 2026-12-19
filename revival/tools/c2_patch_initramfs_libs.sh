#!/bin/bash
set -e
I=/root/c2/initramfs49-full
cp -L /root/sp_rootfs/lib/libstdc++.so.6 "$I/lib/libstdc++.so.6"
cp -L /root/sp_rootfs/lib/libz.so.1 "$I/lib/libz.so.1"
# verify python binary's libs and init
ls -lh "$I/lib/libstdc++.so.6" "$I/lib/libz.so.1"
cd "$I"
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full.cpio.gz
ls -lh /root/c2/initramfs49-full.cpio.gz