#!/bin/bash
D="/mnt/h/Ai projects/SonicPad/artifacts/phase0b/qt-browser.myclass.txt"
awk '/^  436500:/,/^  4366a0:/' "$D" | head -180