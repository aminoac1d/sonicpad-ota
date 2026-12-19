#!/bin/sh
# Phase 0C-3 physical-test rollback. Prepared only; do NOT execute now.
# Stops only processes whose command line still references the test root,
# then removes that root. Never stops or changes stock SonicPad services.
set -eu
[ "${C3_CONFIRM_ROLLBACK:-}" = "YES" ] || {
    echo "REFUSING: set C3_CONFIRM_ROLLBACK=YES to run the physical-test rollback" >&2
    exit 2
}
TEST_ROOT=${C3_TEST_ROOT:-/mnt/UDISK/.c3-physical-test}
KEEP=${C3_KEEP_TEST_DIR:-0}
[ "$(id -u)" = "0" ] || { echo "must be root" >&2; exit 1; }
if [ ! -d "$TEST_ROOT" ]; then
    echo "ROLLBACK: no test directory at $TEST_ROOT"
    exit 0
fi
for name in moonraker klipper; do
    f="$TEST_ROOT/$name.pid"
    [ -f "$f" ] || continue
    p=$(cat "$f" 2>/dev/null || true)
    case "$p" in ''|*[!0-9]*) echo "ROLLBACK: invalid pid file $f"; continue ;; esac
    if [ -r "/proc/$p/cmdline" ] && grep -q "$TEST_ROOT" "/proc/$p/cmdline" 2>/dev/null; then
        kill "$p" 2>/dev/null || true
        echo "ROLLBACK: stopped test process $name pid=$p"
    else
        echo "ROLLBACK: pid $p ($name) no longer references test root; not touched"
    fi
done
# Refuse to remove the directory while a process still references it.
if ps 2>/dev/null | grep -v grep | grep -q "$TEST_ROOT"; then
    echo "ROLLBACK: processes still reference $TEST_ROOT; inspect manually" >&2
    ps 2>/dev/null | grep "$TEST_ROOT" >&2
    exit 1
fi
rm -f "$TEST_ROOT/ACTIVE" "$TEST_ROOT/klipper.pid" "$TEST_ROOT/moonraker.pid"
if [ "$KEEP" = "1" ]; then
    echo "ROLLBACK: test processes stopped; kept $TEST_ROOT for log collection"
else
    rm -rf "$TEST_ROOT"
    echo "ROLLBACK: test processes stopped and $TEST_ROOT removed"
fi
echo "ROLLBACK: stock /etc/init.d, /usr, /overlay and /mnt/UDISK/printer_config* were never touched"
