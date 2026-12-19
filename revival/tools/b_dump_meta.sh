#!/bin/bash
B="/mnt/h/Ai projects/SonicPad/artifacts/device/files/qt-browser"
O="/mnt/h/Ai projects/SonicPad/artifacts/phase0b"
aarch64-linux-gnu-objdump -d --demangle --no-show-raw-insn --start-address=0x436278 --stop-address=0x436b5c "$B" > "$O/qt-browser.myclass.txt"
awk '/^0000/{print}' "$O/qt-browser.myclass.txt" | head
echo "--- 436278..436500 ---"
awk '/^  436278:/,/^  436500:/' "$O/qt-browser.myclass.txt" | head -180