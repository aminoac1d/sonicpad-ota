#!/bin/bash
B="/mnt/h/Ai projects/SonicPad/artifacts/device/files/qt-browser"
O="/mnt/h/Ai projects/SonicPad/artifacts/phase0b"
for pair in "onJsonMsg:0x40d3dc" "setLocalMachineInfo:0x41c268" "reboot:0x40cbf4" "flipScreen:0x411e7c" "recordLogs:0x414af8" "getConfig:0x411c30" "setConfig:0x411da8" "getAdaptation:0x41132c" "setAdaptation:0x411308" "loadfinished:0x410f58" "unzip:0x41bfac" "onUrlChange:0x40ce00" "setbrightness:0x410f18"; do
  name=${pair%%:*}; addr=${pair##*:}
  a=$((addr)); b=$((a+0x500))
  aarch64-linux-gnu-objdump -d --demangle --no-show-raw-insn --start-address=$a --stop-address=$b "$B" > "$O/myclass_$name.txt"
done