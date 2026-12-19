#!/bin/bash
set +e
R=/root/sp_rootfs
for f in "$R/etc/init.d/klipper_service" "$R/etc/init.d/klipper_service.2" "$R/etc/init.d/klipper_service.3" "$R/etc/init.d/klipper_service.4"; do echo "== $(basename $f) =="; grep -E "PRINTER_|PRINTER_CONFIG|PRINTER_DEFAULT|PROG=|command|procd_set_param command" "$f"; done
for i in 1 2 3 4; do
  suf=""; [ "$i" != "1" ] && suf="$i"
  f="$R/usr/share/klipper-brain/printer_config$suf/printer.cfg"
  m="$R/usr/share/klipper-brain/printer_config$suf/moonraker.conf"
  echo "== printer $i configs =="; [ -f "$m" ] && grep -E "port:|host:|klippy_uds_address|trusted_clients|cors_domains" "$m" | head -20; [ -f "$f" ] && grep -nE "serial:|restart_method|\[mcu" "$f" | head -10
done
echo "== list printer config dirs =="; ls -ld "$R/usr/share/klipper-brain"/printer_config* 2>/dev/null