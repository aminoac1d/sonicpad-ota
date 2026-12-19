#!/bin/bash
I=/root/c2/initramfs49-full/opt/sonicpad-runtime
du -sh "$I"/* 2>/dev/null | sort -h
echo "== counts =="; find "$I/site/klipper" -type f | wc -l; find "$I/site/moonraker" -type f | wc -l; find "$I/python" -type f | wc -l
echo "== compare dirs =="; du -sh /root/c2/initramfs49-full; du -sh "$I"