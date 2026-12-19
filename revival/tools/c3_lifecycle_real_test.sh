#!/bin/bash
set -e
rm -rf /root/c3-lifecycle-real
cd "/mnt/h/Ai projects/SonicPad"
python3 tools/c3_lifecycle.py install /root/c3-lifecycle-real /root/c2/c3-runtime-bundle.tar.gz c3-20261219 \
  --sha256 b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11 --strip-top \
  > /root/c2/c3-lifecycle-real-install.json 2> /root/c2/c3-lifecycle-real-install.err
python3 tools/c3_lifecycle.py activate /root/c3-lifecycle-real c3-20261219 > /root/c2/c3-lifecycle-real-activate.json
python3 tools/c3_lifecycle.py status /root/c3-lifecycle-real > /root/c2/c3-lifecycle-real-status.json
cat /root/c2/c3-lifecycle-real-install.json