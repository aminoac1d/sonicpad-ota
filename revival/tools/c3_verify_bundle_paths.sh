#!/bin/bash
set -u
B=/root/c2/c3-runtime-bundle.tar.gz
ls -l "$B" || true
echo "== top-level =="
tar -tzf "$B" | head -30
echo "== expected paths =="
for p in sonicpad-runtime/python/bin/python3.12 sonicpad-runtime/klipper/klippy/klippy.py sonicpad-runtime/dict/klipper.dict sonicpad-runtime/moonraker/moonraker/moonraker.py sonicpad-runtime/site/klipper sonicpad-runtime/site/moonraker sonicpad-runtime/site/guard/sitecustomize.py sonicpad-runtime/site/python-can sonicpad-runtime/lib; do
  if tar -tzf "$B" "$p" >/dev/null 2>&1; then echo "OK $p"; else echo "MISSING $p"; fi
done