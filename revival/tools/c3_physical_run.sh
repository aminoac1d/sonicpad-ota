#!/bin/sh
# Phase 0C-3 reversible physical test. PREPARED ONLY; DO NOT EXECUTE as part
# of the current phase. It deliberately refuses without an explicit operator
# confirmation and never reads or writes a physical printer device.
set -eu

[ "${C3_PHYSICAL_TEST_CONFIRM:-}" = "YES" ] || {
    echo "REFUSING: set C3_PHYSICAL_TEST_CONFIRM=YES only after an approved physical-test review" >&2
    exit 2
}

TEST_ROOT=${C3_TEST_ROOT:-/mnt/UDISK/.c3-physical-test}
BUNDLE=${C3_BUNDLE:-/mnt/UDISK/c3-physical/runtime.tar.gz}
EXPECTED=${C3_BUNDLE_SHA256:-}
PORT=${C3_PORT:-17125}
DURATION=${C3_DURATION:-300}
KEEP=${C3_KEEP_TEST_DIR:-0}
KPID=""
MPID=""
cleanup() {
    set +e
    # PIDs are recorded in files; only stop a PID whose command line still
    # belongs to this test root. Never touch stock services by name.
    for name in moonraker klipper; do
        f="$TEST_ROOT/$name.pid"
        if [ -f "$f" ]; then
            p=$(cat "$f")
            if [ -n "$p" ] && grep -q "$TEST_ROOT" "/proc/$p/cmdline" 2>/dev/null; then
                kill "$p" 2>/dev/null
            fi
        fi
    done
    [ -n "$MPID" ] && kill "$MPID" 2>/dev/null
    [ -n "$KPID" ] && kill "$KPID" 2>/dev/null
    wait "$MPID" 2>/dev/null
    wait "$KPID" 2>/dev/null
    rm -f "$TEST_ROOT/ACTIVE" "$TEST_ROOT/klipper.pid" "$TEST_ROOT/moonraker.pid"
    if [ "$KEEP" = "1" ]; then
        echo "CLEANUP: test processes stopped; test directory kept at $TEST_ROOT (logs preserved)"
    else
        rm -rf "$TEST_ROOT"
        echo "CLEANUP: test processes stopped; test directory removed $TEST_ROOT"
    fi
}
trap cleanup EXIT INT TERM

[ "$(id -u)" = "0" ] || { echo "must be root" >&2; exit 1; }
[ -f "$BUNDLE" ] || { echo "bundle missing: $BUNDLE" >&2; exit 1; }
[ ! -e "$TEST_ROOT" ] || { echo "refusing: $TEST_ROOT already exists; inspect/cleanup it manually" >&2; exit 1; }
grep -q ' /mnt/UDISK ' /proc/mounts || { echo "/mnt/UDISK not mounted" >&2; exit 1; }
mem=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
[ "$mem" -ge 524288 ] || { echo "insufficient MemAvailable: ${mem}kB" >&2; exit 1; }
disk=$(df -Pk /mnt/UDISK | awk 'NR==2 {print $4}')
[ "$disk" -ge 1048576 ] || { echo "insufficient UDISK free: ${disk}kB" >&2; exit 1; }
if awk 'BEGIN{bad=0} {split($2,a,":"); if ($4=="0A" && (a[2]=="42E5"||a[2]=="42E6"||a[2]=="42E7"||a[2]=="42E8")) bad=1} END{exit !bad}' /proc/net/tcp; then
    echo "test port 17125-17128 is already in use" >&2
    exit 1
fi
if [ -n "$EXPECTED" ]; then
    actual=$(sha256sum "$BUNDLE" | awk '{print $1}')
    [ "$actual" = "$EXPECTED" ] || { echo "bundle hash mismatch" >&2; exit 1; }
fi

umask 077
mkdir -p "$TEST_ROOT/runtime" "$TEST_ROOT/config" "$TEST_ROOT/data/moonraker" \
         "$TEST_ROOT/logs" "$TEST_ROOT/data/home" "$TEST_ROOT/data/tmp"
echo "ACTIVE $(date)" > "$TEST_ROOT/ACTIVE"
export HOME="$TEST_ROOT/data/home"
export TMPDIR="$TEST_ROOT/data/tmp"
export XDG_CACHE_HOME="$TEST_ROOT/data/home/.cache"
tar -xzf "$BUNDLE" -C "$TEST_ROOT/runtime"
R="$TEST_ROOT/runtime/sonicpad-runtime"
[ -x "$R/python/bin/python3.12" ] || { echo "runtime tree missing python binary: $R" >&2; exit 1; }
KPY="$R/python/bin/python3.12"
KDIR="$R/klipper/klippy"
MDIR="$R/moonraker/moonraker"

cat > "$TEST_ROOT/config/printer.cfg" <<EOF
# Physical-test-only Klipper simulation configuration.
# -d host-simulator dictionary is used; no real serial/CAN/GPIO device is named.
[mcu]
serial: $TEST_ROOT/data/simulated_mcu_absent

[printer]
kinematics: none
max_velocity: 300
max_accel: 3000
EOF

cat > "$TEST_ROOT/config/moonraker.conf" <<EOF
[server]
host: 127.0.0.1
port: $PORT
klippy_uds_address: $TEST_ROOT/data/klippy_uds

[authorization]
trusted_clients:
  127.0.0.1

[file_manager]
config_path: $TEST_ROOT/config
log_path: $TEST_ROOT/logs

[machine]
provider: none

[history]
[octoprint_compat]
EOF

# Refuse any accidental hardware path in the generated test config.
if grep -E '/dev/(tty|serial|mmcblk|gpio|can)|canbus|by-id' "$TEST_ROOT/config/printer.cfg" "$TEST_ROOT/config/moonraker.conf"; then
    echo "refusing: generated test configuration references physical hardware" >&2
    exit 1
fi

cd "$KDIR"
PYTHONPATH="$R/site/guard:$R/site/klipper:$R/site/python-can" \
PYTHONDONTWRITEBYTECODE=1 "$KPY" klippy/klippy.py "$TEST_ROOT/config/printer.cfg" \
    -d "$R/dict/klipper.dict" -o "$TEST_ROOT/data/klipper.out" \
    -a "$TEST_ROOT/data/klippy_uds" -I "$TEST_ROOT/data/klippy_input" \
    -l "$TEST_ROOT/data/klipper.log" >"$TEST_ROOT/logs/klipper.stdout" 2>&1 &
KPID=$!
echo "$KPID" > "$TEST_ROOT/klipper.pid"
i=0
while [ ! -S "$TEST_ROOT/data/klippy_uds" ] && [ "$i" -lt 120 ]; do sleep 1; i=$((i+1)); done
[ -S "$TEST_ROOT/data/klippy_uds" ] || { echo "Klipper socket did not appear" >&2; tail -20 "$TEST_ROOT/data/klipper.log" >&2; exit 1; }

PYTHONPATH="$R/site/guard:$R/site/moonraker:$R/moonraker" \
PYTHONDONTWRITEBYTECODE=1 "$KPY" "$MDIR/moonraker.py" \
    -d "$TEST_ROOT/data/moonraker" -c "$TEST_ROOT/config/moonraker.conf" \
    -l "$TEST_ROOT/data/moonraker.log" >"$TEST_ROOT/logs/moonraker.stdout" 2>&1 &
MPID=$!
echo "$MPID" > "$TEST_ROOT/moonraker.pid"

health() {
    "$KPY" -c "import json,sys,urllib.request
try:
 r=json.load(urllib.request.urlopen('http://127.0.0.1:$PORT/server/info',timeout=3))['result']
 p=json.load(urllib.request.urlopen('http://127.0.0.1:$PORT/printer/info',timeout=3))['result']
 sys.exit(0 if r.get('klippy_connected') and r.get('klippy_state')=='ready' and p.get('state')=='ready' else 1)
except Exception:
 sys.exit(1)" >/dev/null 2>&1
}
i=0
while ! health && [ "$i" -lt 180 ]; do sleep 1; i=$((i+1)); done
if ! health; then
    echo "simulated runtime did not become healthy" >&2
    tail -30 "$TEST_ROOT/data/moonraker.log" >&2 2>/dev/null
    exit 1
fi
echo "C3_PHYSICAL_TEST_HEALTHY port=$PORT"
# Simulated printing traffic only; the MCU is the dictionary/pty simulator.
"$KPY" -c "import urllib.parse,urllib.request
for s in ('M114','M104 S200','M140 S60','G4 P100','M104 S0','M140 S0'):
 urllib.request.urlopen('http://127.0.0.1:$PORT/printer/gcode/script?script='+urllib.parse.quote(s),timeout=10).read()
print('simulated gcode accepted')"
echo "C3_PHYSICAL_TEST_READY port=$PORT duration=${DURATION}s; stock services were not modified"
i=0
while [ "$i" -lt "$DURATION" ]; do sleep 5; i=$((i+5)); done
"$KPY" -c "import json,urllib.request; print(json.load(urllib.request.urlopen('http://127.0.0.1:$PORT/server/info',timeout=5))['result']['klippy_state'])"
echo "C3_PHYSICAL_TEST_PASSISH (explicit PASS requires operator review of logs)"
