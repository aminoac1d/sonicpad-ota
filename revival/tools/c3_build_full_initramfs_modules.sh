#!/bin/bash
set -e
I=/root/c2/initramfs49-full
R="$I/opt/sonicpad-runtime"
cp "/mnt/h/Ai projects/SonicPad/tools/c3_load_modules.py" "$R/tools/c3_load_modules.py"
cp "/mnt/h/Ai projects/SonicPad/tools/c3_syscall_probe.py" "$R/tools/c3_syscall_probe.py"
cp "/mnt/h/Ai projects/SonicPad/tools/c3_wait_http.py" "$R/tools/c3_wait_http.py"
cp "/mnt/h/Ai projects/SonicPad/tools/c3_full_http_probe.py" "$R/tools/c3_full_http_probe.py"
cp "/mnt/h/Ai projects/SonicPad/tools/c3_python_can_test.py" "$R/tools/c3_python_can_test.py"
cp "/mnt/h/Ai projects/SonicPad/tools/c2_ws_probe.py" "$R/tools/c2_ws_probe.py"
rm -rf "$R/site/python-can"; mkdir -p "$R/site/python-can"; cp -a /root/c2/can-site/. "$R/site/python-can/"
cp "/mnt/h/Ai projects/SonicPad/tools/c3_full_init.sh" "$I/init"; chmod +x "$I/init"
cd "$I"
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full-c3.cpio.gz
ls -lh /root/c2/initramfs49-full-c3.cpio.gz