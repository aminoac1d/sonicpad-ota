#!/bin/bash
set +e
for f in /mnt/h/Ai\ projects/SonicPad/tools/c3_physical_preflight.sh /mnt/h/Ai\ projects/SonicPad/tools/c3_physical_run.sh /mnt/h/Ai\ projects/SonicPad/tools/c3_physical_rollback.sh; do
  echo "== $(basename "$f") =="
  qemu-aarch64 -L /root/sp_rootfs /root/sp_rootfs/bin/busybox ash -n "$f" 2>&1
  echo "syntax_rc=$?"
done
chmod +x /mnt/h/Ai\ projects/SonicPad/tools/c3_physical_*.sh /mnt/h/Ai\ projects/SonicPad/tools/c3_four_instance_test.sh 2>/dev/null || true