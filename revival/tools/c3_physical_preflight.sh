#!/bin/sh
# Phase 0C-4 physical-test preflight. READ-ONLY: performs no device writes.
# Fixed paths, fixed C3 bundle SHA-256, archive-layout validation, and
# read-only baseline checks. No physical-test runtime is started here.
set -u

LIB=/mnt/UDISK/c3-physical/c3_physical_lib.sh
if [ ! -f "$LIB" ] || [ -L "$LIB" ]; then
    echo "PREFLIGHT: FAIL: helper library missing or symlink: $LIB" >&2
    exit 1
fi
. "$LIB"

if ! c3_require_no_overrides; then
    echo "PREFLIGHT: RESULT=FAIL"
    exit 1
fi
if ! c3_validate_fixed_layout; then
    echo "PREFLIGHT: RESULT=FAIL"
    exit 1
fi

FAIL=0
say() { echo "PREFLIGHT: $*"; }
fail() { say "FAIL: $*"; FAIL=1; }

[ "$(id -u)" = "0" ] || fail "must run as root for stable service/process visibility"
grep -q ' /mnt/UDISK ' /proc/mounts || fail "/mnt/UDISK is not mounted"
grep -q ' /rom ' /proc/mounts || fail "/rom is not mounted"

for t in sha256sum tar awk df dd tr; do
    command -v "$t" >/dev/null 2>&1 || fail "required applet missing: $t"
done

mem=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo 2>/dev/null)
[ -n "$mem" ] || fail "cannot read MemAvailable"
[ -z "$mem" ] || [ "$mem" -ge "$C3_MIN_MEM_PREFLIGHT_KB" ] || \
    fail "MemAvailable=${mem}kB below preflight minimum ${C3_MIN_MEM_PREFLIGHT_KB}kB"

disk=$(df -Pk /mnt/UDISK 2>/dev/null | awk 'NR==2 {print $4}')
[ -n "$disk" ] || fail "cannot read /mnt/UDISK free space"
[ -z "$disk" ] || [ "$disk" -ge "$C3_MIN_DISK_PREFLIGHT_KB" ] || \
    fail "/mnt/UDISK free=${disk}kB below preflight minimum ${C3_MIN_DISK_PREFLIGHT_KB}kB"

if [ -e /proc/pressure/memory ]; then
    say "memory PSI is available"
else
    say "memory PSI unavailable (expected on Linux 4.9); using MemAvailable"
fi

# Mandatory fixed hash and archive-layout validation, both before extraction.
if c3_validate_bundle_hash; then
    if ! c3_validate_archive "$C3_BUNDLE"; then
        fail "bundle archive layout rejected"
    fi
else
    fail "bundle SHA-256 not valid"
fi

# Test port is fixed and must be free. Stock ports 7125-7128 must be listening.
if c3_port_listening_hex "$C3_TEST_PORT_HEX"; then
    fail "isolated test port 17125 is already in use"
fi
for h in $C3_STOCK_PORT_HEXES; do
    c3_port_listening_hex "$h" || fail "stock Moonraker listening port (hex $h) is not listening"
done

# Require the stock Klipper/Moonraker baseline to exist before testing.
counts=$(c3_count_stock_services)
moon=$(printf '%s\n' "$counts" | awk '{print $1}')
klipper=$(printf '%s\n' "$counts" | awk '{print $2}')
mcu=$(printf '%s\n' "$counts" | awk '{print $3}')
[ "$moon" -ge 4 ] || fail "expected >=4 stock moonraker processes, found ${moon:-0}"
[ "$klipper" -ge 1 ] || fail "expected >=1 stock klippy process, found ${klipper:-0}"
[ "$mcu" -ge 1 ] || fail "expected >=1 stock klipper_mcu process, found ${mcu:-0}"
uds=0
for f in /tmp/klippy_uds*; do
    [ -S "$f" ] && uds=$((uds+1))
done
[ "$uds" -ge 1 ] || fail "no stock /tmp/klippy_uds* socket found"

update_report=$(sh "$C3_UPDATE_CHECK" 2>&1)
update_rc=$?
if [ "$update_rc" != "0" ]; then
    fail "update-state safety check ($update_rc): $update_report"
else
    say "update-state safety: $update_report"
fi

say "stock services: moonraker=$moon klipper=$klipper klipper_mcu=$mcu klippy_uds=$uds"
say "MemAvailable=${mem}kB; UDISK free=${disk}kB"
say "test root=$C3_TEST_ROOT; bundle=$C3_BUNDLE"
say "test port=17125; fixed bundle SHA-256 validated"

if [ "$FAIL" = "1" ]; then
    say "RESULT=FAIL"
    exit 1
fi
say "RESULT=PASS"
exit 0
