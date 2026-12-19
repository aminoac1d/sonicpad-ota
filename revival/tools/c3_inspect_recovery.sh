#!/bin/bash
set +e
R=/root/sp_rootfs
echo "== recovery / partition scripts =="
find "$R" -maxdepth 5 \( -iname "*recovery*" -o -iname "*partition*" -o -iname "recovery.sh" \) 2>/dev/null | head -40
echo "== likely UI/system scripts =="
ls "$R/usr/sbin" 2>/dev/null | grep -iE "recovery|swupdate|update" | head -20
ls "$R/etc/init.d" 2>/dev/null | head -50
echo "== boot dir =="
ls -lh "$R/boot" 2>/dev/null | head