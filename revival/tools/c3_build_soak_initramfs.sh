#!/bin/bash
# Build a full-system 4.9.228 soak initramfs with the extended stability harness.
set -e
I=/root/c2/initramfs49-full
R=$I/opt/sonicpad-runtime
WP="/mnt/h/Ai projects/SonicPad"
cp "$WP/tests/portable-shell/c3_extended_stability.py" "$R/tools/c3_extended_stability.py"
# The C3 full config uses /opt/runtime/gcodes; adapt to the initramfs runtime path.
sed 's#/opt/runtime#/opt/sonicpad-runtime#g' "$WP/artifacts/phase0c3/proto/printer-sim-full.cfg" \
  > "$R/config/printer-sim-full.cfg"
python3 - <<'PY'
p = "/root/c2/initramfs49-full/init"
s = open(p).read()
s = s.replace("klippy.py $R/config/printer-sim.cfg", "klippy.py $R/config/printer-sim-full.cfg")
marker = 'read UP REST < /proc/uptime; echo "C3_DIAGNOSTICS=$UP" > /dev/console'
soak = '''if [ "$WRC" = "0" ]; then
  echo "C3_SOAK_BEGIN" > /dev/console
  C3_HOST=127.0.0.1 C3_PORT=7125 C3_PING_SECONDS=5 C3_RECONNECT_SECONDS=60 \\
  C3_TIMEOUT_SECONDS=60 C3_TIMEOUT_PERIOD_SECONDS=240 \\
  C3_RESTART_SECONDS=300 C3_RESTART_PERIOD_SECONDS=600 C3_PROGRESS_SECONDS=30 \\
    $R/python/bin/python3.12 $R/tools/c3_extended_stability.py 600 /tmp/c3-4.9-soak \\
      > /tmp/c3-4.9-soak.log 2>&1
  echo "C3_SOAK_END rc=$?" > /dev/console
  cat /tmp/c3-4.9-soak.log > /dev/console 2>&1
  echo "C3_SOAK_SUMMARY_BEGIN" > /dev/console
  cat /tmp/c3-4.9-soak/c3-extended-summary.json > /dev/console 2>&1
  echo "C3_SOAK_SUMMARY_END" > /dev/console
fi
'''
if "C3_SOAK_BEGIN" not in s:
    if marker not in s:
        raise SystemExit("C3_DIAGNOSTICS marker not found")
    s = s.replace(marker, soak + marker, 1)
open(p, "w").write(s)
PY
cd "$I"
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full-c3-soak.cpio.gz
ls -lh /root/c2/initramfs49-full-c3-soak.cpio.gz
