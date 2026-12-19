#!/bin/bash
M=/root/c2/src/moonraker-0.11.0
python3 - <<'PY'
import pathlib
for p in ["/root/c2/src/moonraker-0.11.0/moonraker/components/authorization.py"]:
    pass
PY
W="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/moonraker/libnacl/__init__.py"
sed -n '1,120p' "$W"