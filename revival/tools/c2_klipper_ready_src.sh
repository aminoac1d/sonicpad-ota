#!/bin/bash
K=/root/c2/src/klipper-0.14.0
grep -n -B8 -A20 "message_ready" "$K/klippy/klippy.py" | head -120