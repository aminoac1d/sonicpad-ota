#!/bin/sh
# Phase 0C-4 manual rollback for an interrupted physical test.
# Only removes the fixed, owned test root after confirming the ownership
# marker, stopping identity-verified test processes, and confirming no process
# still references the test root. Never touches stock services.
set -u

[ "${C3_CONFIRM_ROLLBACK:-}" = "YES" ] || {
    echo "REFUSING: set C3_CONFIRM_ROLLBACK=YES only after reviewing the interrupted test" >&2
    exit 2
}
LIB=/mnt/UDISK/c3-physical/c3_physical_lib.sh
if [ ! -f "$LIB" ] || [ -L "$LIB" ]; then
    echo "ROLLBACK: helper library missing or symlink: $LIB" >&2
    exit 1
fi
. "$LIB"
if ! c3_require_no_overrides; then exit 1; fi

if [ ! -e "$C3_TEST_ROOT" ] && [ ! -L "$C3_TEST_ROOT" ]; then
    echo "ROLLBACK: no test directory at $C3_TEST_ROOT"
    exit 0
fi
if [ -L "$C3_TEST_ROOT" ] || [ ! -d "$C3_TEST_ROOT" ]; then
    echo "ROLLBACK: refusing non-directory or symlink test root $C3_TEST_ROOT" >&2
    exit 1
fi
if ! c3_owner_marker_valid "$C3_TEST_ROOT"; then
    echo "ROLLBACK: refusing unowned directory (missing/invalid owner marker): $C3_TEST_ROOT" >&2
    exit 1
fi
if c3_owner_runner_active "$C3_TEST_ROOT"; then
    echo "ROLLBACK: test runner recorded in owner marker is still active; stop it first" >&2
    exit 1
fi

rc=0
c3_stop_recorded_process monitor || rc=1
c3_stop_recorded_process moonraker || rc=1
c3_stop_recorded_process klipper || rc=1
if ! c3_root_processes_clear; then
    rc=1
fi
if [ "$rc" != 0 ]; then
    echo "ROLLBACK: process termination not confirmed; keeping owned root $C3_TEST_ROOT" >&2
    exit 1
fi
if [ "${C3_KEEP_TEST_DIR:-0}" = "1" ]; then
    echo "ROLLBACK: test processes stopped; owned directory kept at $C3_TEST_ROOT for logs"
    exit 0
fi
rm -rf "$C3_TEST_ROOT" || {
    echo "ROLLBACK: failed to remove owned test root $C3_TEST_ROOT" >&2
    exit 1
}
echo "ROLLBACK: stopped test processes and removed owned test root $C3_TEST_ROOT"
echo "ROLLBACK: stock services and fixed deployment files were not touched"
exit 0
