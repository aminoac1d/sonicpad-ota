#!/bin/bash
# Offline four-printer-instance port-mapping test. Run only when not colliding
# with other WSL test processes; uses qemu-user + extracted device rootfs.
set -e
R=/root/c2/initramfs49-full/opt/sonicpad-runtime
PY=/root/c2/python/bin/python3.12
BASE=/root/c2/four-instance
rm -rf "$BASE"
mkdir -p "$BASE"
PIDS=""
cleanup() {
  for p in $PIDS; do kill "$p" 2>/dev/null || true; done
  # The test command lines all include $BASE; this is a test-only safety net
  # for qemu/timeout descendants and never targets stock services.
  pkill -f "$BASE" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM
rm -f /tmp/klippy_uds /tmp/klippy_uds2 /tmp/klippy_uds3 /tmp/klippy_uds4
for idx in 1 2 3 4; do
  port=$((7124 + idx))
  uds="/tmp/klippy_uds"
  [ "$idx" != "1" ] && uds="/tmp/klippy_uds$idx"
  d="$BASE/i$idx"
  mkdir -p "$d/data" "$d/logs"
  cat > "$d/printer.cfg" <<EOF
[mcu]
serial: $d/simulated_mcu_absent

[printer]
kinematics: none
max_velocity: 300
max_accel: 3000
EOF
  cat > "$d/moonraker.conf" <<EOF
[server]
host: 127.0.0.1
port: $port
klippy_uds_address: $uds

[authorization]
trusted_clients:
  127.0.0.1
  ::1

[file_manager]
config_path: $d
log_path: $d/logs

[machine]
provider: none

[history]
[octoprint_compat]
EOF
  (cd "$R/klipper" && \
    PYTHONPATH="/root/c2/clock-guard:$R/site/klipper:$R/site/python-can" \
    PYTHONDONTWRITEBYTECODE=1 timeout 900 qemu-aarch64 -L /root/sp_rootfs "$PY" \
      klippy/klippy.py "$d/printer.cfg" -d "$R/dict/klipper.dict" \
      -o "$d/data/klipper.out" -a "$uds" -I "$d/data/klippy_input" \
      -l "$d/data/klipper.log" >"$d/logs/klipper.stdout" 2>&1) &
  PIDS="$PIDS $!"
  # wait for this Klipper socket
  j=0; while [ ! -S "$uds" ] && [ $j -lt 120 ]; do sleep 1; j=$((j+1)); done
  [ -S "$uds" ] || { echo "instance $idx Klipper socket missing"; exit 1; }
  (PYTHONPATH="/root/c2/clock-guard:$R/site/moonraker:$R/moonraker" \
    LD_LIBRARY_PATH="/root/c2/runtime/lib:/root/sp_rootfs/usr/lib" \
    PYTHONDONTWRITEBYTECODE=1 timeout 900 qemu-aarch64 -L /root/sp_rootfs "$PY" \
      "$R/moonraker/moonraker/moonraker.py" -d "$d/data" -c "$d/moonraker.conf" \
      -l "$d/data/moonraker.log" >"$d/logs/moonraker.stdout" 2>&1) &
  PIDS="$PIDS $!"
done
# Wait for all four HTTP endpoints.
i=0
while [ $i -lt 180 ]; do
  ok=1
  for port in 7125 7126 7127 7128; do
    curl -fsS --max-time 2 "http://127.0.0.1:$port/server/info" >/dev/null 2>&1 || ok=0
  done
  [ "$ok" = "1" ] && break
  sleep 1; i=$((i+1))
done
curl -fsS --max-time 2 http://127.0.0.1:7125/server/info >/dev/null || { echo "four-instance not ready"; exit 1; }
python3 "/mnt/h/Ai projects/SonicPad/tools/c3_four_port_probe.py" | tee /root/c2/four-instance/probe.log
cp /root/c2/four-instance/probe.log "/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/four-port-instance-probe.log"
