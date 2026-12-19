#!/bin/bash
sed -n '1,80p' "/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/moonraker/libnacl/sign.py"
echo "== moonraker authorization usage =="; grep -n -A5 -B5 "Signer\|Verifier" /root/c2/src/moonraker-0.11.0/moonraker/components/authorization.py | head -80