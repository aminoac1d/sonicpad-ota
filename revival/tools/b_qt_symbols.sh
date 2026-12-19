#!/bin/bash
B="/mnt/h/Ai projects/SonicPad/artifacts/device/files/qt-browser"
O="/mnt/h/Ai projects/SonicPad/artifacts/phase0b"
readelf -sW "$B" | awk '$8 ~ /MyClass|ReplyTimeout/ {print}' | c++filt | sort -k2 | head -80
echo "=== strings: interesting patterns ==="
strings -a -n 4 "$B" > "$O/qt-browser.strings.txt"
grep -nE "MyClass|getConfig|setConfig|getAdaptation|setAdaptation|recordLogs|flipScreen|onUrlChange|webMsgEvent|qmlMsgEvent|/usr/share|/etc/|/mnt/|/proc/|/sys/|/dev/|http|run.sh|init.d|reboot|system\(|\.conf|\.json" "$O/qt-browser.strings.txt" | head -120
echo "=== total strings ==="; wc -l "$O/qt-browser.strings.txt"