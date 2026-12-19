#!/bin/bash
set +e
D="/mnt/h/Ai projects/SonicPad/artifacts/firmware/extract-1.0.6.54.20/swu"
ls -lh "$D" | head -20
if [ -f "$D/kernel" ]; then file "$D/kernel"; xxd -l 96 "$D/kernel"; strings -a "$D/kernel" | grep -iE "Linux version|Android|FDT|sunxi|Image" | head -15; fi