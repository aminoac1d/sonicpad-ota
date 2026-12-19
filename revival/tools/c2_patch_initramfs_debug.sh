#!/bin/bash
set -e
pgrep -af "qemu-system-aarch64" || true
pkill -f "qemu-system-aarch64 -M virt.*vmlinuz-4.9.0-13-arm64" 2>/dev/null || true
I=/root/c2/initramfs49-full
python3 - <<'PY'
p='/root/c2/initramfs49-full/init'
s=open(p).read()
needle='echo "klipper_socket=$([ -S /tmp/klippy_uds ] && echo yes || echo no)" > /dev/console\n'
debug='''echo "klipper_socket=$([ -S /tmp/klippy_uds ] && echo yes || echo no)" > /dev/console
if [ ! -S /tmp/klippy_uds ]; then
  echo "KLIPPER_START_FAILED" > /dev/console
  echo "--- klipper.log ---" > /dev/console
  cat /tmp/klipper.log > /dev/console 2>&1
  echo "--- klipper.stdout ---" > /dev/console
  cat /tmp/klipper.stdout > /dev/console 2>&1
  echo "--- dev ---" > /dev/console
  ls -l /dev/ptmx /dev/pts /tmp > /dev/console 2>&1
  echo "FULL49_TEST_DONE" > /dev/console
  poweroff -f
fi
'''
if debug not in s:
    s=s.replace(needle, debug)
open(p,'w').write(s)
print("patched init", needle in s)
PY
grep -n "KLIPPER_START_FAILED\|klipper_socket" "$I/init" | head
cd "$I"
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full.cpio.gz
ls -lh /root/c2/initramfs49-full.cpio.gz