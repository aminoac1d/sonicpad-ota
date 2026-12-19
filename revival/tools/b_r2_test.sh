#!/bin/bash
B="/mnt/h/Ai projects/SonicPad/artifacts/device/files/qt-browser"
r2 -q -e scr.color=0 -e bin.relocs.apply=true -c "aa; s 0x40d3dc; afi; echo ---; pdf" "$B" 2>/dev/null | head -70