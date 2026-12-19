#!/bin/bash
B="/mnt/h/Ai projects/SonicPad/artifacts/device/files/qt-browser"
O="/mnt/h/Ai projects/SonicPad/artifacts/phase0b"
readelf -rW "$B" > "$O/qt-browser.relocs.txt"
readelf -sW "$B" > "$O/qt-browser.dynsym.txt"
aarch64-linux-gnu-objdump -d -j .plt --no-show-raw-insn "$B" | head -20