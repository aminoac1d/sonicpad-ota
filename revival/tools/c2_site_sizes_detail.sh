#!/bin/bash
P="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site"
echo "== klipper top =="; du -sh "$P/klipper"/* 2>/dev/null | sort -h | tail -10
echo "== moonraker top =="; du -sh "$P/moonraker"/* 2>/dev/null | sort -h | tail -15
echo "== compare exact greenlet sizes =="; du -sh "$P/klipper/greenlet" /root/c2/initramfs49-full/opt/sonicpad-runtime/site/klipper/greenlet
du -sh "$P/moonraker/PIL" /root/c2/initramfs49-full/opt/sonicpad-runtime/site/moonraker/PIL