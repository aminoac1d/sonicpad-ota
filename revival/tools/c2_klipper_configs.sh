#!/bin/bash
K=/root/c2/src/klipper-0.14.0
echo "== test configs =="; ls "$K/test/klippy"/*.cfg | head -30
echo "== printer configs matching ender/creality =="; find "$K/config" -maxdepth 1 -iname "*ender*" -o -iname "*creality*" | head -30
echo "== sample simple test cfg =="; sed -n '1,80p' "$K/test/klippy/bltouch.cfg" 2>/dev/null
echo "== klippy options / batch =="; grep -n "debuginput\|debugoutput\|exit\|request_exit" "$K/klippy/klippy.py" | head -40