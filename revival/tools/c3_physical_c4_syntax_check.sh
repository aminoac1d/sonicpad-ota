#!/bin/bash
set +e
for f in /mnt/h/Ai\ projects/SonicPad/tools/c3_physical_lib.sh /mnt/h/Ai\ projects/SonicPad/tools/c3_physical_preflight.sh /mnt/h/Ai\ projects/SonicPad/tools/c3_physical_run.sh /mnt/h/Ai\ projects/SonicPad/tools/c3_physical_rollback.sh; do
  echo "== $(basename "$f") =="
  qemu-aarch64 -L /root/sp_rootfs /root/sp_rootfs/bin/busybox ash -n "$f" 2>&1
  echo "syntax_rc=$?"
done
python3 -m py_compile "/mnt/h/Ai projects/SonicPad/tools/c3_physical_monitor.py" 2>&1
echo pycompile_rc=$?