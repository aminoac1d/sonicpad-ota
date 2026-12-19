#!/bin/sh
# Phase 0C-3 physical-test preflight. READ-ONLY: performs no device writes.
# This file is prepared only; do NOT run it as part of Phase 0C-3.
set -u
TEST_ROOT=${C3_TEST_ROOT:-/mnt/UDISK/.c3-physical-test}
BUNDLE=${C3_BUNDLE:-/mnt/UDISK/c3-physical/runtime.tar.gz}
EXPECTED=${C3_BUNDLE_SHA256:-}
MIN_MEM_KB=${C3_MIN_MEM_KB:-524288}
MIN_DISK_KB=${C3_MIN_DISK_KB:-1048576}
PORT=${C3_PORT:-17125}
FAIL=0
say() { echo "PREFLIGHT: $*"; }
fail() { say "FAIL: $*"; FAIL=1; }

[ "$(id -u)" = "0" ] || fail "must run as root on the SonicPad (read-only checks still require stable visibility)"
grep -q ' /mnt/UDISK ' /proc/mounts || fail "/mnt/UDISK is not mounted"
grep -q ' /rom ' /proc/mounts || fail "/rom is not mounted"

mem=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo 2>/dev/null)
[ -n "$mem" ] || fail "cannot read MemAvailable"
[ -z "$mem" ] || [ "$mem" -ge "$MIN_MEM_KB" ] || fail "MemAvailable=${mem}kB below required ${MIN_MEM_KB}kB"

disk=$(df -Pk /mnt/UDISK 2>/dev/null | awk 'NR==2 {print $4}')
[ -n "$disk" ] || fail "cannot read /mnt/UDISK free space"
[ -z "$disk" ] || [ "$disk" -ge "$MIN_DISK_KB" ] || fail "/mnt/UDISK free=${disk}kB below required ${MIN_DISK_KB}kB"

[ -f "$BUNDLE" ] || fail "runtime bundle not found: $BUNDLE"
if [ -n "$EXPECTED" ]; then
    command -v sha256sum >/dev/null 2>&1 || fail "sha256sum not available"
    if command -v sha256sum >/dev/null 2>&1; then
        actual=$(sha256sum "$BUNDLE" | awk '{print $1}')
        [ "$actual" = "$EXPECTED" ] || fail "bundle sha256 mismatch: expected=$EXPECTED actual=$actual"
    fi
fi

# The test uses isolated loopback ports 17125-17128 (0x42E5-0x42E8 in /proc/net/tcp).
if awk 'BEGIN{bad=0} {split($2,a,":"); if ($4=="0A" && (a[2]=="42E5"||a[2]=="42E6"||a[2]=="42E7"||a[2]=="42E8")) bad=1} END{exit !bad}' /proc/net/tcp; then
    fail "one or more isolated test ports 17125-17128 are already in use"
fi

[ -e "$TEST_ROOT/ACTIVE" ] && fail "a previous physical test is marked ACTIVE at $TEST_ROOT"
[ -e "$TEST_ROOT" ] && say "WARN: previous $TEST_ROOT exists; inspect before running"

if ps 2>/dev/null | grep -q '[s]wupdate'; then
    fail "swupdate process is running; refuse to test during an update"
fi

# Record the stock service state for the operator without changing it.
say "stock Moonraker/Klipper PIDs: $(ps 2>/dev/null | grep -E '[m]oonraker.py|[k]lippy.py' | awk '{print $1}' | tr '\n' ' ')"
say "test root: $TEST_ROOT"
say "bundle: $BUNDLE"
say "isolated port: $PORT"

if [ "$FAIL" = "1" ]; then
    say "RESULT=FAIL"
    exit 1
fi
say "RESULT=PASS"
exit 0
