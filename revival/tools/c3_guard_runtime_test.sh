#!/bin/bash
# Combined clock-defect/guard + WebSocket/heartbeat/timeout integration test.
# Uses qemu-user with the device glibc, the private clock shim, and the guard.
set -e
R=/root/c2/initramfs49-full/opt/sonicpad-runtime
PY=/root/c2/python/bin/python3.12
BASE=/root/c2/guard-runtime-test
WP="/mnt/h/Ai projects/SonicPad"
rm -rf "$BASE"
mkdir -p "$BASE/gcodes" "$BASE/moonraker-data" "$BASE/logs" "$BASE/home" "$BASE/tmp"
# Keep WSL's private guard copy in sync with the workspace source.
mkdir -p /root/c2/clock-guard
cp "$WP/artifacts/phase0c3/clock/guard/sitecustomize.py" /root/c2/clock-guard/sitecustomize.py
PIDS=""
cleanup() {
  for p in $PIDS; do kill "$p" 2>/dev/null || true; done
  pkill -f "$BASE" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM
# Show the asyncio resolution seen under shim+guard.
PYTHONPATH="/root/c2/clock-guard:$R/site/klipper:$R/site/python-can" \
  qemu-aarch64 -L /root/sp_rootfs -E LD_PRELOAD=/opt/c3-clock/clockres_bug.so \
  "$PY" -c "import asyncio,time; loop=asyncio.new_event_loop(); print('guarded_resolution', time.get_clock_info('monotonic').resolution, 'loop', loop._clock_resolution); loop.close()" \
  > "$BASE/resolution.txt" 2>&1
cat "$BASE/resolution.txt"
sed -e "s#/tmp/klipper_host_mcu#$BASE/simulated_mcu_absent#" \
    -e "s#/opt/runtime/gcodes#$BASE/gcodes#" \
    "$WP/artifacts/phase0c3/proto/printer-sim-full.cfg" > "$BASE/printer.cfg"
sed -e "s#host: 0.0.0.0#host: 127.0.0.1#" \
    -e "s#port: 7125#port: 7125#" \
    -e "s#/tmp/klippy_uds#$BASE/klippy_uds#" \
    -e "s#/opt/runtime/config#$BASE#" \
    -e "s#/tmp/moonraker-logs#$BASE/logs#" \
    "$WP/artifacts/phase0c3/proto/moonraker.cfg" > "$BASE/moonraker.cfg"
(cd "$R/klipper" && \
  PYTHONPATH="/root/c2/clock-guard:$R/site/klipper:$R/site/python-can" \
  PYTHONDONTWRITEBYTECODE=1 HOME="$BASE/home" TMPDIR="$BASE/tmp" \
  qemu-aarch64 -L /root/sp_rootfs -E LD_PRELOAD=/opt/c3-clock/clockres_bug.so \
    "$PY" klippy/klippy.py "$BASE/printer.cfg" -d "$R/dict/klipper.dict" \
    -o "$BASE/klipper.out" -a "$BASE/klippy_uds" -I "$BASE/klippy_input" \
    -l "$BASE/klipper.log" >"$BASE/logs/klipper.stdout" 2>&1) &
PIDS="$PIDS $!"
i=0; while [ ! -S "$BASE/klippy_uds" ] && [ $i -lt 120 ]; do sleep 1; i=$((i+1)); done
[ -S "$BASE/klippy_uds" ] || { echo "guard-test Klipper socket missing"; exit 1; }
(cd "$R/klipper" && \
  PYTHONPATH="/root/c2/clock-guard:$R/site/moonraker:$R/moonraker" \
  LD_LIBRARY_PATH="/root/c2/runtime/lib:/root/sp_rootfs/usr/lib" \
  PYTHONDONTWRITEBYTECODE=1 HOME="$BASE/home" TMPDIR="$BASE/tmp" \
  qemu-aarch64 -L /root/sp_rootfs -E LD_PRELOAD=/opt/c3-clock/clockres_bug.so \
    "$PY" "$R/moonraker/moonraker/moonraker.py" -d "$BASE/moonraker-data" \
    -c "$BASE/moonraker.cfg" -l "$BASE/moonraker.log" \
    >"$BASE/logs/moonraker.stdout" 2>&1) &
PIDS="$PIDS $!"
i=0
while [ $i -lt 180 ]; do
  if curl -fsS --max-time 2 http://127.0.0.1:7125/server/info >/dev/null 2>&1; then break; fi
  sleep 1; i=$((i+1))
done
curl -fsS --max-time 2 http://127.0.0.1:7125/server/info >/dev/null || { echo "guard-test not ready"; exit 1; }
cd "$WP"
C3_HOST=127.0.0.1 C3_PORT=7125 C3_PING_SECONDS=5 C3_RECONNECT_SECONDS=20 \
C3_TIMEOUT_SECONDS=10 C3_TIMEOUT_PERIOD_SECONDS=30 C3_RESTART_SECONDS=30 \
C3_RESTART_PERIOD_SECONDS=60 C3_PROGRESS_SECONDS=10 \
python3 tests/portable-shell/c3_extended_stability.py 75 "$BASE/orchestrator" \
  > "$BASE/orchestrator.out" 2>&1
cat "$BASE/orchestrator.out"
cp "$BASE/resolution.txt" "$WP/artifacts/phase0c3/clock/guard-runtime-resolution.txt"
cp "$BASE/orchestrator/c3-extended-summary.json" "$WP/artifacts/phase0c3/clock/guard-runtime-summary.json"
