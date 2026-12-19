#!/bin/bash
set +e
R=/root/sp_rootfs
echo "== recovery.sh =="; sed -n '1,240p' "$R/usr/share/script/recovery.sh"
echo "== moonraker_service =="; cat "$R/etc/init.d/moonraker_service"
echo "== moonraker_service.2 =="; cat "$R/etc/init.d/moonraker_service.2"
echo "== klipper_service =="; cat "$R/etc/init.d/klipper_service"
echo "== klipper_service.2 =="; cat "$R/etc/init.d/klipper_service.2"