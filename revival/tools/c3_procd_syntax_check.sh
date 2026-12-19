#!/bin/bash
set +e
for f in /mnt/h/Ai\ projects/SonicPad/artifacts/phase0c3/procd/sonicpad_klipper_modern /mnt/h/Ai\ projects/SonicPad/artifacts/phase0c3/procd/sonicpad_moonraker_modern; do
  echo "== $(basename "$f") =="
  qemu-aarch64 -L /root/sp_rootfs /root/sp_rootfs/bin/busybox ash -n "$f" 2>&1
  echo "syntax_rc=$?"
done