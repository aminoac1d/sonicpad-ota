#!/bin/bash
set -e
SRC=/root/c2/dl
DST="/mnt/h/Ai projects/SonicPad/sources/upstream/c2"
mkdir -p "$DST"
for f in klipper-v0.14.0.tar.gz moonraker-v0.11.0.tar.gz cpython-3.12.16-aarch64-unknown-linux-gnu-install_only.tar.gz; do
  if [ ! -f "$DST/$f" ]; then cp "$SRC/$f" "$DST/$f"; fi
done
ls -lh "$DST"
sha256sum "$DST"/*.tar.gz