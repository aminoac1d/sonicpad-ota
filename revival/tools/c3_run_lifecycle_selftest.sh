#!/bin/bash
set +e
cd /mnt/h/Ai\ projects/SonicPad
LIFECYCLE_OUT="/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/lifecycle-selftest.json" timeout 180 python3 tools/c3_lifecycle_selftest.py > /root/c2/c3-lifecycle-selftest.log 2>&1
rc=$?
echo "rc=$rc"
tail -60 /root/c2/c3-lifecycle-selftest.log