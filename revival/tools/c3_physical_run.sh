#!/bin/sh
# Phase 0C-4 reversible isolated physical-test runner.
# PREPARED FOR APPROVAL AND OFFLINE REHEARSAL; DO NOT RUN ON THE PHYSICAL
# SONICPAD WITHOUT AN APPROVED PHYSICAL-TEST WINDOW.
#
# Safety properties:
# - fixed test root and bundle; no path/port/threshold overrides;
# - mandatory fixed SHA-256 and archive layout validation before extraction;
# - atomic owned-directory creation and unique owner marker;
# - no G-code, heating, movement, extrusion or homing commands;
# - five-second continuous monitoring with automatic abort;
# - identity/start-time checked process shutdown before owned-file removal.
set -u

[ "${C3_PHYSICAL_TEST_CONFIRM:-}" = "YES" ] || {
    echo "REFUSING: set C3_PHYSICAL_TEST_CONFIRM=YES only after an approved physical-test review" >&2
    exit 2
}

LIB=/mnt/UDISK/c3-physical/c3_physical_lib.sh
if [ ! -f "$LIB" ] || [ -L "$LIB" ]; then
    echo "REFUSING: helper library missing or symlink: $LIB" >&2
    exit 1
fi
. "$LIB"
if ! c3_require_no_overrides; then exit 1; fi

DURATION=${C3_DURATION:-300}
case "$DURATION" in ''|*[!0-9]*) echo "REFUSING: invalid C3_DURATION" >&2; exit 2 ;; esac
[ "$DURATION" -ge 1 ] && [ "$DURATION" -le 3600 ] || {
    echo "REFUSING: C3_DURATION must be 1..3600 seconds" >&2; exit 2; }
KEEP=${C3_KEEP_TEST_DIR:-0}
case "$KEEP" in 0|1) ;; *) echo "REFUSING: C3_KEEP_TEST_DIR must be 0 or 1" >&2; exit 2 ;; esac

# Read-only validation, mandatory SHA-256, archive-layout validation and
# environment checks. No trap or directory is installed before this passes.
sh "$C3_PHYSICAL_DIR/c3_physical_preflight.sh" || {
    echo "C3_PHYSICAL_TEST_REFUSED preflight" >&2
    exit 1
}
if ! c3_validate_fixed_layout; then exit 1; fi
if ! c3_validate_bundle_hash; then exit 1; fi
if ! c3_validate_archive "$C3_BUNDLE"; then exit 1; fi

OWNED=0
TOKEN=
CLEANUP_DONE=0
KPID=
MPID=
MONPID=
KSTART=
MSTART=
MONSTART=

cleanup() {
    [ "$CLEANUP_DONE" = 1 ] && return 0
    CLEANUP_DONE=1
    set +e
    if [ "$OWNED" != 1 ] || ! c3_owner_token_matches "$C3_TEST_ROOT" "$TOKEN"; then
        echo "CLEANUP: refusing to remove unowned or mismatched test root $C3_TEST_ROOT" >&2
        return 1
    fi
    rc=0
    c3_stop_recorded_process monitor || rc=1
    c3_stop_recorded_process moonraker || rc=1
    c3_stop_recorded_process klipper || rc=1
    [ -n "$MONPID" ] && wait "$MONPID" 2>/dev/null
    [ -n "$MPID" ] && wait "$MPID" 2>/dev/null
    [ -n "$KPID" ] && wait "$KPID" 2>/dev/null
    if ! c3_root_processes_clear; then
        rc=1
    fi
    if [ "$rc" != 0 ]; then
        echo "CLEANUP: process termination not confirmed; keeping owned root $C3_TEST_ROOT" >&2
        return 1
    fi
    if [ "$KEEP" = 1 ]; then
        echo "CLEANUP: test processes stopped; owned directory kept at $C3_TEST_ROOT for logs"
        return 0
    fi
    rm -rf "$C3_TEST_ROOT" || {
        echo "CLEANUP: failed to remove owned test root $C3_TEST_ROOT" >&2
        return 1
    }
    echo "CLEANUP: stopped test processes and removed owned test root $C3_TEST_ROOT"
    return 0
}

# Atomic ownership: mkdir fails if anything already exists at the fixed root.
umask 077
if ! mkdir "$C3_TEST_ROOT"; then
    echo "REFUSING: cannot atomically create fixed test root $C3_TEST_ROOT" >&2
    exit 1
fi
OWNED=1
TOKEN=$(cat /proc/sys/kernel/random/uuid 2>/dev/null || true)
[ -n "$TOKEN" ] || TOKEN="$$-$(date +%s)"
if ! c3_write_owner_marker "$C3_TEST_ROOT" "$TOKEN"; then
    rm -f "$C3_TEST_ROOT/OWNER" 2>/dev/null
    rmdir "$C3_TEST_ROOT" 2>/dev/null
    echo "REFUSING: could not write ownership marker" >&2
    exit 1
fi
trap cleanup EXIT
trap 'echo "C3-PHYSICAL: interrupted by signal" >&2; exit 1' HUP INT TERM

mkdir -p "$C3_TEST_ROOT/runtime" "$C3_TEST_ROOT/config" \
         "$C3_TEST_ROOT/data/moonraker" "$C3_TEST_ROOT/logs" \
         "$C3_TEST_ROOT/data/home" "$C3_TEST_ROOT/data/tmp" || exit 1
export HOME="$C3_TEST_ROOT/data/home"
export TMPDIR="$C3_TEST_ROOT/data/tmp"
export XDG_CACHE_HOME="$C3_TEST_ROOT/data/home/.cache"

# Extraction is only reachable after mandatory hash and member-layout checks.
tar -xzf "$C3_BUNDLE" -C "$C3_TEST_ROOT/runtime" || {
    echo "C3_PHYSICAL_TEST_FAILED extraction" >&2; exit 1; }
R="$C3_TEST_ROOT/runtime/sonicpad-runtime"
KPY="$R/python/bin/python3.12"
KDIR="$R/klipper"
KPYPATH="$R/klipper/klippy/klippy.py"
MDIR="$R/moonraker/moonraker"
MPYPATH="$MDIR/moonraker.py"
DICT="$R/dict/klipper.dict"
PRIVLIB="$R/lib/libsodium.so.18"
MONITOR="$C3_MONITOR"

for f in "$KPY" "$KPYPATH" "$DICT" "$MPYPATH" "$PRIVLIB" "$R/site/guard/sitecustomize.py"; do
    [ -f "$f" ] || { echo "C3_PHYSICAL_TEST_FAILED missing extracted path: $f" >&2; exit 1; }
done
[ -x "$KPY" ] || { echo "C3_PHYSICAL_TEST_FAILED python not executable: $KPY" >&2; exit 1; }
for d in "$R/site/klipper" "$R/site/moonraker" "$R/site/python-can"; do
    [ -d "$d" ] || { echo "C3_PHYSICAL_TEST_FAILED missing extracted directory: $d" >&2; exit 1; }
done
echo "C3_PHYSICAL_TEST_EXTRACTED bundle=$C3_BUNDLE sha256=$C3_BUNDLE_SHA"

# Snapshot stock services before starting any test process. The monitor will
# require continuity; stock klippy readiness is recorded but not required.
"$KPY" "$MONITOR" snapshot "$C3_TEST_ROOT" || {
    echo "C3_PHYSICAL_TEST_FAILED stock baseline" >&2; exit 1; }

cat > "$C3_TEST_ROOT/config/printer.cfg" <<EOF
# Physical-test-only simulation configuration. No physical hardware path.
[mcu]
serial: $C3_TEST_ROOT/data/simulated_mcu_absent

[printer]
kinematics: none
max_velocity: 300
max_accel: 3000
EOF

cat > "$C3_TEST_ROOT/config/moonraker.conf" <<EOF
[server]
host: 127.0.0.1
port: $C3_TEST_PORT
klippy_uds_address: $C3_TEST_ROOT/data/klippy_uds

[authorization]
trusted_clients:
  127.0.0.1

[file_manager]
config_path: $C3_TEST_ROOT/config
log_path: $C3_TEST_ROOT/logs

[machine]
provider: none

[history]
[octoprint_compat]
EOF

if grep -E '/dev/(tty|serial|mmcblk|gpio|can|i2c|spi|mem|kmem)|canbus|by-id' \
      "$C3_TEST_ROOT/config/printer.cfg" "$C3_TEST_ROOT/config/moonraker.conf"; then
    echo "C3_PHYSICAL_TEST_FAILED generated configuration references physical hardware" >&2
    exit 1
fi

# Correct extracted layout: cwd is $R/klipper and script is klippy/klippy.py.
cd "$KDIR" || exit 1
PYTHONPATH="$R/site/guard:$R/site/klipper:$R/site/python-can" \
LD_LIBRARY_PATH="$R/lib:/lib:/usr/lib" \
PYTHONDONTWRITEBYTECODE=1 HOME="$C3_TEST_ROOT/data/home" TMPDIR="$C3_TEST_ROOT/data/tmp" \
"$KPY" "$KPYPATH" "$C3_TEST_ROOT/config/printer.cfg" \
    -d "$DICT" -o "$C3_TEST_ROOT/data/klipper.out" \
    -a "$C3_TEST_ROOT/data/klippy_uds" -I "$C3_TEST_ROOT/data/klippy_input" \
    -l "$C3_TEST_ROOT/data/klipper.log" >"$C3_TEST_ROOT/logs/klipper.stdout" 2>&1 &
KPID=$!
c3_record_process klipper "$KPID" || { echo "C3_PHYSICAL_TEST_FAILED klipper record" >&2; exit 1; }
KSTART=$(cat "$C3_TEST_ROOT/klipper.starttime" 2>/dev/null || true)

i=0
while [ ! -S "$C3_TEST_ROOT/data/klippy_uds" ] && [ "$i" -lt 120 ]; do
    if ! c3_pid_matches "$KPID" "$KSTART" "$C3_TEST_ROOT"; then
        echo "C3_PHYSICAL_TEST_FAILED klipper exited before socket" >&2
        exit 1
    fi
    sleep 1; i=$((i+1))
done
[ -S "$C3_TEST_ROOT/data/klippy_uds" ] || {
    echo "C3_PHYSICAL_TEST_FAILED klipper socket did not appear" >&2; exit 1; }

PYTHONPATH="$R/site/guard:$R/site/moonraker:$R/moonraker" \
LD_LIBRARY_PATH="$R/lib:/lib:/usr/lib" \
PYTHONDONTWRITEBYTECODE=1 HOME="$C3_TEST_ROOT/data/home" TMPDIR="$C3_TEST_ROOT/data/tmp" \
"$KPY" "$MPYPATH" -d "$C3_TEST_ROOT/data/moonraker" \
    -c "$C3_TEST_ROOT/config/moonraker.conf" -l "$C3_TEST_ROOT/data/moonraker.log" \
    >"$C3_TEST_ROOT/logs/moonraker.stdout" 2>&1 &
MPID=$!
c3_record_process moonraker "$MPID" || { echo "C3_PHYSICAL_TEST_FAILED moonraker record" >&2; exit 1; }
MSTART=$(cat "$C3_TEST_ROOT/moonraker.starttime" 2>/dev/null || true)

i=0
while :; do
    "$KPY" "$MONITOR" probe "$C3_TEST_ROOT" "$C3_TEST_PORT" >/dev/null 2>&1
    probe_rc=$?
    if [ "$probe_rc" = 0 ]; then break; fi
    if [ "$probe_rc" = 2 ]; then
        echo "C3_PHYSICAL_TEST_FAILED test listener or process ownership conflict" >&2
        exit 1
    fi
    if ! c3_pid_matches "$KPID" "$KSTART" "$C3_TEST_ROOT"; then
        echo "C3_PHYSICAL_TEST_FAILED klipper exited during startup" >&2; exit 1
    fi
    if ! c3_pid_matches "$MPID" "$MSTART" "$C3_TEST_ROOT"; then
        echo "C3_PHYSICAL_TEST_FAILED moonraker exited during startup" >&2; exit 1
    fi
    i=$((i+1))
    if [ "$i" -ge 180 ]; then
        echo "C3_PHYSICAL_TEST_FAILED simulated runtime health timeout" >&2; exit 1
    fi
    sleep 1
done
echo "C3_PHYSICAL_TEST_HEALTHY port=$C3_TEST_PORT"

# Start the five-second continuous monitor. It checks memory/PSI, stock PIDs,
# stock listeners/HTTP health/UDS, test process identity/health, test listener
# ownership, unexpected /dev access, and disk free/growth.
"$KPY" "$MONITOR" monitor "$C3_TEST_ROOT" "$C3_TEST_PORT" \
    >"$C3_TEST_ROOT/logs/monitor.log" 2>&1 &
MONPID=$!
c3_record_process monitor "$MONPID" || { echo "C3_PHYSICAL_TEST_FAILED monitor record" >&2; exit 1; }
MONSTART=$(cat "$C3_TEST_ROOT/monitor.starttime" 2>/dev/null || true)

i=0
while [ ! -f "$C3_TEST_ROOT/MONITOR_READY" ]; do
    if [ -f "$C3_TEST_ROOT/MONITOR_FAILURE" ]; then
        echo "C3_PHYSICAL_TEST_ABORT $(cat "$C3_TEST_ROOT/MONITOR_FAILURE" 2>/dev/null)" >&2
        exit 1
    fi
    if ! c3_pid_matches "$MONPID" "$MONSTART" "$C3_TEST_ROOT"; then
        echo "C3_PHYSICAL_TEST_ABORT monitor exited before ready" >&2
        exit 1
    fi
    i=$((i+1))
    if [ "$i" -ge 30 ]; then
        echo "C3_PHYSICAL_TEST_ABORT monitor readiness timeout" >&2
        exit 1
    fi
    sleep 1
done
echo "C3_PHYSICAL_TEST_READY port=$C3_TEST_PORT duration=${DURATION}s"
printf 'READY port=%s duration=%s\n' "$C3_TEST_PORT" "$DURATION" > "$C3_TEST_ROOT/STATUS"

end=$(($(date +%s) + DURATION))
while [ "$(date +%s)" -lt "$end" ]; do
    if [ -f "$C3_TEST_ROOT/MONITOR_FAILURE" ]; then
        echo "C3_PHYSICAL_TEST_ABORT $(cat "$C3_TEST_ROOT/MONITOR_FAILURE" 2>/dev/null)" >&2
        exit 1
    fi
    if ! c3_pid_matches "$KPID" "$KSTART" "$C3_TEST_ROOT" || \
       ! c3_pid_matches "$MPID" "$MSTART" "$C3_TEST_ROOT" || \
       ! c3_pid_matches "$MONPID" "$MONSTART" "$C3_TEST_ROOT"; then
        echo "C3_PHYSICAL_TEST_ABORT test or monitor process exited" >&2
        exit 1
    fi
    sleep 1
done

if ! "$KPY" "$MONITOR" health "$C3_TEST_PORT"; then
    echo "C3_PHYSICAL_TEST_ABORT final health failure" >&2
    exit 1
fi
echo "C3_PHYSICAL_TEST_COMPLETED duration=${DURATION}s; no G-code commands were sent"
exit 0
