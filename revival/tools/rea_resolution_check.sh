#!/bin/bash
B="/mnt/h/Ai projects/SonicPad/artifacts/device/files/qt-browser"
O="/mnt/h/Ai projects/SonicPad/artifacts/phase0b"
{
  echo "== tool versions =="
  r2 -v | head -1
  aarch64-linux-gnu-objdump --version | head -1
  readelf --version | head -1
  echo "== r2 info =="
  r2 -q -e scr.color=0 -c "iI" "$B" 2>/dev/null | head -20
  echo "== r2 disassembly at MyClass static_metacall (0x436278) =="
  r2 -q -e scr.color=0 -c "s 0x436278; pd 8" "$B" 2>/dev/null
  echo "== readelf MyClass dynsym =="
  readelf -sW "$B" | awk '$8 ~ /MyClass/ {print}' | c++filt
} > "$O/rea_limitation_resolution.log" 2>&1
cat "$O/rea_limitation_resolution.log" | head -60