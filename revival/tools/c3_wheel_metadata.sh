#!/bin/bash
set -e
cd /root/c2/c3-wheelhouse 2>/dev/null || { mkdir -p /root/c2/c3-wheelhouse; cp "/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/proto/wheels/"*.whl /root/c2/c3-wheelhouse/; }
python3 - <<'PY'
import zipfile,glob
for p in glob.glob('/root/c2/c3-wheelhouse/python_can-*.whl'):
    with zipfile.ZipFile(p) as z:
        md=[n for n in z.namelist() if n.endswith('/METADATA')][0]
        t=z.read(md).decode()
        print([l for l in t.splitlines() if l.startswith('Requires-Dist') or l.startswith('Name:') or l.startswith('Version:')])
PY