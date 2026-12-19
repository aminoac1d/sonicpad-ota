#!/bin/bash
B="/mnt/h/Ai projects/SonicPad/artifacts/device/files/qt-browser"
O="/mnt/h/Ai projects/SonicPad/artifacts/phase0b"
aarch64-linux-gnu-objdump -d --demangle --no-show-raw-insn --start-address=0x40d3dc --stop-address=0x411308 "$B" > "$O/onJsonMsg_full.txt"
wc -l "$O/onJsonMsg_full.txt"