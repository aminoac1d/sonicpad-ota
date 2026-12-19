#!/bin/bash
K=/root/c2/src/klipper-0.14.0
grep -n -A30 -B10 "DICTDIR\|simulator\|dict" "$K/scripts/ci-build.sh" | head -120
echo "== Makefile dictionary target =="; grep -n -A8 -B3 "dict" "$K/Makefile" | head -80
echo "== out dict possible =="; find "$K" -name "*.dict" | head