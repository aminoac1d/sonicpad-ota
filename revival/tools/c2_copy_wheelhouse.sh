#!/bin/bash
set -e
SRC=/root/c2/src/moonraker-0.11.0/scripts/python_wheels
DST="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/moonraker_wheelhouse"
mkdir -p "$DST"; cp "$SRC"/*.whl "$DST"/ 2>/dev/null || true
ls -lh "$DST"