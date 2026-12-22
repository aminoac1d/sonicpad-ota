#!/bin/sh
# Controlled restart of the printing/runtime services after a release switch.
# Does not touch nginx, Django, Qt, stock hardware services, UDISK configs or
# printer calibration data.
set -u
SERVICES="klipper_service klipper_service.2 klipper_service.3 klipper_service.4 \
moonraker_service moonraker_service.2 moonraker_service.3 moonraker_service.4 \
sonicpad-builder sonicpad-routing-proxy"
for s in $SERVICES; do
    [ -x "/etc/init.d/$s" ] && /etc/init.d/"$s" stop >/dev/null 2>&1 || true
done
sleep 1
for s in $SERVICES; do
    [ -x "/etc/init.d/$s" ] && /etc/init.d/"$s" start >/dev/null 2>&1 || true
done
exit 0
