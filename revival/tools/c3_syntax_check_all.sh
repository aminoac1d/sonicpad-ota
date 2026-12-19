#!/bin/bash
set +e
cd /mnt/h/Ai\ projects/SonicPad
for f in tools/c3_*.sh; do bash -n "$f" || echo "SYNTAX_FAIL $f"; done
python3 -m py_compile tools/c3_lifecycle.py tools/c3_lifecycle_selftest.py tools/c3_four_port_probe.py 2>&1
echo "syntax-check-complete"