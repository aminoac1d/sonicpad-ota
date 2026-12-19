#!/bin/bash
set -e
I=/root/c2/initramfs49-full
python3 - <<'PY'
p="/root/c2/initramfs49-full/init"
s=open(p).read()
s=s.replace("  $R/python/bin/python3.12 $R/tools/c3_python_can_test.py > /dev/console 2>&1",
            "  PYTHONPATH=$R/site/klipper:$R/site/python-can $R/python/bin/python3.12 $R/tools/c3_python_can_test.py > /dev/console 2>&1")
open(p,"w").write(s)
PY
grep -n "c3_python_can_test" "$I/init"
cd "$I"
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full-c3.cpio.gz
ls -lh /root/c2/initramfs49-full-c3.cpio.gz