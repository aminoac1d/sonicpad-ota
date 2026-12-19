#!/bin/bash
cd /root/c2/dl
python3 - <<'PY'
import gzip,re
txt=gzip.open('stretch-arm64-Packages.gz','rt',errors='replace').read()
for stanza in txt.split('\n\n'):
    if stanza.startswith('Package: linux-image-4.9.0-13-arm64\n'):
        print(stanza)
        break
PY