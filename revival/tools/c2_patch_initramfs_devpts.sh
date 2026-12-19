#!/bin/bash
set -e
pgrep -af "qemu-system-aarch64" || true
pkill -f "qemu-system-aarch64 -M virt.*vmlinuz-4.9.0-13-arm64" 2>/dev/null || true
I=/root/c2/initramfs49-full
sed -i 's|mount -t devtmpfs devtmpfs /dev|mount -t devtmpfs devtmpfs /dev\nmkdir -p /dev/pts\nmount -t devpts devpts /dev/pts|' "$I/init"
# also mkdir /dev/pts before mount is too late; replace order: remove old pre-created dir? ensure after devtmpfs creation we mkdir.
grep -n "devpts\|devtmpfs\|mount -t tmpfs" "$I/init"
cd "$I"
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full.cpio.gz
ls -lh /root/c2/initramfs49-full.cpio.gz