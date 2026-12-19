#!/bin/bash
set -e
I=/root/c2/initramfs49-full/opt
echo "== apparent vs allocated =="
du -sh --apparent-size "$I/sonicpad-runtime"
du -sh "$I/sonicpad-runtime"
tar -C "$I" -czf /root/c2/runtime-bundle.tar.gz sonicpad-runtime
ls -lh /root/c2/runtime-bundle.tar.gz
echo "== per component apparent =="
du -sh --apparent-size "$I/sonicpad-runtime/python" "$I/sonicpad-runtime/site/klipper" "$I/sonicpad-runtime/site/moonraker" "$I/sonicpad-runtime/klipper" "$I/sonicpad-runtime/moonraker"
echo "== full initramfs gz =="; ls -lh /root/c2/initramfs49-full.cpio.gz