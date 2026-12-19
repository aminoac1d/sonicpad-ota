#!/bin/bash
set +e
for d in /root/sp_rootfs/usr/share/klippy-env /root/sp_rootfs/usr/share/moonraker-env /root/sp_rootfs/usr/share/creality-env /root/sp_rootfs/usr/share/klipper /root/sp_rootfs/usr/share/moonraker /root/sp_rootfs/usr/share/klipper-brain; do
  if [ -e "$d" ]; then du -sh --apparent-size "$d"; else echo "MISSING $d"; fi
done
ls /root/sp_rootfs/usr/share | grep -E "klipper|moonraker|creality" | head -30