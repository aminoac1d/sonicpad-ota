#!/bin/bash
set -e
A="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2"
mkdir -p "$A/qemu-logs"
for f in klipper-linux.log klipper-linux.stdout klipper-live.log klipper-live.stdout moonraker-live.log moonraker-live.stdout klipper-batch2.log klipper-simfull.log klipper-simfull.stdout qemu49-full.log qemu49-min.log; do
  [ -f "/root/c2/$f" ] && cp "/root/c2/$f" "$A/qemu-logs/$f" || true
done
cp /root/c2/runtime-bundle.tar.gz "$A/runtime-bundle.tar.gz" 2>/dev/null || true
ls -lh "$A/qemu-logs" | head