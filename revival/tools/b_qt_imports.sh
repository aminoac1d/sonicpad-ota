#!/bin/bash
B="/mnt/h/Ai projects/SonicPad/artifacts/device/files/qt-browser"
O="/mnt/h/Ai projects/SonicPad/artifacts/phase0b"
readelf -rW "$B" | head -20
echo "--- plt section ---"
readelf -SW "$B" | grep -E "\.plt|\.rela"
echo "--- dynsym/system/QProcess ---"
readelf -sW "$B" | grep -E "system@|QProcess|QSettings|QFile|QJson|ADB|mount|ifconfig|uci|ubus|wifi" | head -40