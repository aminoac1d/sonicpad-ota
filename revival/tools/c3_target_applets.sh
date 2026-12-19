#!/bin/bash
set -u
for n in sh ash awk sed grep sha256sum stat du df ps nc wget curl find readlink mkdir rm kill sleep date tr dd tar; do
  found=0
  for d in /root/sp_rootfs/bin /root/sp_rootfs/usr/bin /root/sp_rootfs/sbin /root/sp_rootfs/usr/sbin; do
    if [ -e "$d/$n" ]; then
      printf '%s -> %s\n' "$n" "$(readlink -f "$d/$n")"
      found=1
      break
    fi
  done
  [ "$found" = 0 ] && printf '%s MISSING\n' "$n"
done