#!/bin/bash
I=/root/c2/initramfs49-full/opt/sonicpad-runtime
for d in "$I/site/klipper" "$I/site/moonraker" "$I/klipper" "$I/moonraker"; do echo "$d: pyc=$(find "$d" -name '*.pyc' | wc -l) py=$(find "$d" -name '*.py' | wc -l)"; done