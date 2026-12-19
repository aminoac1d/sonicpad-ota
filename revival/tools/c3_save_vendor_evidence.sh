#!/bin/bash
set -e
A="/mnt/h/Ai projects/SonicPad/artifacts/phase0c3"
cat > "$A/vendor-port-mapping.txt" <<'EOF'
Vendor printer-instance port / socket mapping (read from official 54.20 rootfs)
mmcblk0p7 rootfsA: 524288 KiB (512 MiB)
mmcblk0p8 rootfsB: 524288 KiB (512 MiB)
mmcblk0p9 rootfs_data: 307200 KiB (300 MiB)
mmcblk0p12 UDISK: 6222639 KiB (~5.93 GiB)
Instance 1: /mnt/UDISK/printer_config  -> Moonraker port 7125, klippy UDS /tmp/klippy_uds
Instance 2: /mnt/UDISK/printer_config2 -> Moonraker port 7126, klippy UDS /tmp/klippy_uds2
Instance 3: /mnt/UDISK/printer_config3 -> Moonraker port 7127, klippy UDS /tmp/klippy_uds3
Instance 4: /mnt/UDISK/printer_config4 -> Moonraker port 7128, klippy UDS /tmp/klippy_uds4
Klipper services: /etc/init.d/klipper_service[.2,.3,.4]
Moonraker services: /etc/init.d/moonraker_service[.2,.3,.4]
Both use USE_PROCD=1 and procd_set_param command/env/oom_adj.
EOF
unsquashfs -s "/mnt/h/Ai projects/SonicPad/artifacts/firmware/extract-1.0.6.54.20/swu/rootfs" > "$A/vendor-rootfs-squashfs.txt"
cp /root/sp_rootfs/usr/share/script/recovery.sh "$A/vendor-recovery.sh.txt"
cp /root/sp_rootfs/etc/init.d/moonraker_service "$A/vendor-moonraker_service.txt"
cp /root/sp_rootfs/etc/init.d/klipper_service "$A/vendor-klipper_service.txt"
ls -lh "$A"/vendor-*