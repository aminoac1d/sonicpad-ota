#!/bin/sh
# Phase 0C-4 shared physical-test constants and safe helpers.
# Sourced by preflight, runner and rollback; never changes stock services.

# Capture whether the caller supplied override-like environment variables
# before this library assigns the fixed defaults.
C3_HAD_TEST_ROOT=${C3_TEST_ROOT+x}
C3_HAD_BUNDLE=${C3_BUNDLE+x}
C3_HAD_BUNDLE_SHA256=${C3_BUNDLE_SHA256+x}
C3_HAD_PORT=${C3_PORT+x}
C3_HAD_MIN_MEM_KB=${C3_MIN_MEM_KB+x}
C3_HAD_MIN_DISK_KB=${C3_MIN_DISK_KB+x}
C3_HAD_MIN_MEM_PREFLIGHT_KB=${C3_MIN_MEM_PREFLIGHT_KB+x}
C3_HAD_MIN_DISK_PREFLIGHT_KB=${C3_MIN_DISK_PREFLIGHT_KB+x}

C3_PHYSICAL_DIR=/mnt/UDISK/c3-physical
C3_TEST_ROOT=/mnt/UDISK/.c3-physical-test
C3_BUNDLE="$C3_PHYSICAL_DIR/runtime.tar.gz"
C3_MONITOR="$C3_PHYSICAL_DIR/c3_physical_monitor.py"
C3_UPDATE_CHECK="$C3_PHYSICAL_DIR/c3_physical_update_check.sh"
C3_LIB="$C3_PHYSICAL_DIR/c3_physical_lib.sh"
C3_BUNDLE_SHA=b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11
C3_TEST_PORT=17125
C3_TEST_PORT_HEX=42E5
C3_STOCK_PORTS="7125 7126 7127 7128"
C3_STOCK_PORT_HEXES="1BD5 1BD6 1BD7 1BD8"

# Thresholds (KiB): preflight leaves margin; continuous monitor aborts earlier.
C3_MIN_MEM_PREFLIGHT_KB=786432
C3_MIN_DISK_PREFLIGHT_KB=1048576
C3_MIN_MEM_ABORT_KB=524288
C3_MIN_DISK_ABORT_KB=524288
C3_MAX_TEST_GROWTH_KB=131072
C3_TERM_WAIT=10
C3_KILL_WAIT=5

c3_err() { echo "C3-PHYSICAL: $*" >&2; }

c3_require_no_overrides() {
    if [ -n "${C3_HAD_TEST_ROOT:-}" ] || [ -n "${C3_HAD_BUNDLE:-}" ] || \
       [ -n "${C3_HAD_BUNDLE_SHA256:-}" ] || [ -n "${C3_HAD_PORT:-}" ] || \
       [ -n "${C3_HAD_MIN_MEM_KB:-}" ] || [ -n "${C3_HAD_MIN_DISK_KB:-}" ] || \
       [ -n "${C3_HAD_MIN_MEM_PREFLIGHT_KB:-}" ] || [ -n "${C3_HAD_MIN_DISK_PREFLIGHT_KB:-}" ]; then
        c3_err "fixed test root, bundle path, SHA-256, port and thresholds cannot be overridden"
        return 1
    fi
}

c3_validate_fixed_layout() {
    [ -d /mnt ] && [ ! -L /mnt ] || { c3_err "/mnt is not a real directory"; return 1; }
    [ -d /mnt/UDISK ] && [ ! -L /mnt/UDISK ] || { c3_err "/mnt/UDISK is not a real directory"; return 1; }
    [ -d "$C3_PHYSICAL_DIR" ] && [ ! -L "$C3_PHYSICAL_DIR" ] || {
        c3_err "$C3_PHYSICAL_DIR is missing or a symlink"; return 1; }
    for f in "$C3_LIB" "$C3_MONITOR" "$C3_UPDATE_CHECK" "$C3_BUNDLE"; do
        [ -f "$f" ] && [ ! -L "$f" ] || { c3_err "required fixed file missing or symlink: $f"; return 1; }
    done
    [ ! -L "$C3_TEST_ROOT" ] && [ ! -e "$C3_TEST_ROOT" ] || {
        c3_err "refusing: test root already exists or is a symlink: $C3_TEST_ROOT"; return 1; }
    return 0
}

c3_test_root_absent() {
    [ ! -L "$C3_TEST_ROOT" ] && [ ! -e "$C3_TEST_ROOT" ]
}

c3_sha256_file() {
    [ -f "$1" ] && [ ! -L "$1" ] || return 1
    sha256sum "$1" 2>/dev/null | awk '{print $1}'
}

c3_validate_bundle_hash() {
    [ -f "$C3_BUNDLE" ] && [ ! -L "$C3_BUNDLE" ] || { c3_err "bundle missing or symlink"; return 1; }
    if ! command -v sha256sum >/dev/null 2>&1; then
        c3_err "sha256sum not available"; return 1
    fi
    actual=$(c3_sha256_file "$C3_BUNDLE") || { c3_err "cannot hash bundle"; return 1; }
    if [ "$actual" != "$C3_BUNDLE_SHA" ]; then
        c3_err "bundle SHA-256 mismatch: expected=$C3_BUNDLE_SHA actual=$actual"
        return 1
    fi
    return 0
}

# Validate every archive member path, member type and symlink target before
# extraction. Required paths are the verified C3 runtime layout.
c3_validate_archive() {
    bundle=$1
    if ! command -v tar >/dev/null 2>&1 || ! command -v awk >/dev/null 2>&1; then
        c3_err "tar/awk not available"; return 1
    fi
    if ! tar -tzf "$bundle" 2>/dev/null | awk '
        BEGIN { seen=0; bad=0 }
        {
            n=$0
            if (n == "" || n ~ /^\// || n ~ /(^|\/)\.\.(\/|$)/) bad=1
            if (n !~ /^sonicpad-runtime(\/|$)/) bad=1
            seen++
            if (n == "sonicpad-runtime/python/bin/python3.12") p1=1
            if (n == "sonicpad-runtime/klipper/klippy/klippy.py") p2=1
            if (n == "sonicpad-runtime/dict/klipper.dict") p3=1
            if (n == "sonicpad-runtime/moonraker/moonraker/moonraker.py") p4=1
            if (n == "sonicpad-runtime/site/guard/sitecustomize.py") p5=1
            if (n == "sonicpad-runtime/site/klipper/") p6=1
            if (n == "sonicpad-runtime/site/moonraker/") p7=1
            if (n == "sonicpad-runtime/site/python-can/") p8=1
            if (n == "sonicpad-runtime/lib/libsodium.so.18") p9=1
        }
        END { exit !(seen > 0 && !bad && p1 && p2 && p3 && p4 && p5 && p6 && p7 && p8 && p9) }
    '; then
        c3_err "bundle archive contains unexpected or missing paths"
        return 1
    fi
    if ! tar -tvzf "$bundle" 2>/dev/null | awk '
        function badlink(name, target,  n, na, i, depth, t, ta, j) {
            if (target ~ /^\//) return 1
            n=split(name, na, "/")
            depth=0
            for (i=1; i<n; i++) {
                if (na[i] == "" || na[i] == ".") continue
                if (na[i] == "..") { depth--; if (depth < 0) return 1 }
                else depth++
            }
            t=split(target, ta, "/")
            for (j=1; j<=t; j++) {
                if (ta[j] == "" || ta[j] == ".") continue
                if (ta[j] == "..") { depth--; if (depth < 1) return 1 }
                else depth++
            }
            return (depth < 1)
        }
        {
            if ($1 ~ /^l/) {
                pos=index($0, " -> ")
                if (pos == 0) { bad=1; next }
                left=substr($0, 1, pos-1)
                target=substr($0, pos+4)
                k=split(left, a, " ")
                if (badlink(a[k], target)) bad=1
            } else if ($1 !~ /^[-d]/) {
                bad=1
            }
        }
        END { exit bad }
    '; then
        c3_err "bundle archive contains unsafe symlinks or unsupported member types"
        return 1
    fi
    return 0
}

c3_port_listening_hex() {
    h=$1
    for f in /proc/net/tcp /proc/net/tcp6; do
        [ -r "$f" ] || continue
        if awk -v h="$h" 'NR > 1 && $4 == "0A" { split($2, a, ":"); if (a[2] == h) found=1 } END { exit !found }' "$f"; then
            return 0
        fi
    done
    return 1
}

c3_count_stock_services() {
    moon=0; klipper=0; mcu=0
    for d in /proc/[0-9]*; do
        [ -r "$d/cmdline" ] || continue
        cmd=$(tr '\0' ' ' < "$d/cmdline" 2>/dev/null || true)
        case "$cmd" in *"$C3_TEST_ROOT"*) continue ;; esac
        case "$cmd" in *moonraker.py*) moon=$((moon+1)) ;; esac
        case "$cmd" in *klipper_mcu*) mcu=$((mcu+1)) ;; esac
        case "$cmd" in *klippy.py*) klipper=$((klipper+1)) ;; esac
    done
    echo "$moon $klipper $mcu"
}

c3_process_starttime() {
    [ -r "/proc/$1/stat" ] || return 1
    awk '{print $22}' "/proc/$1/stat" 2>/dev/null
}

c3_process_cmdline() {
    [ -r "/proc/$1/cmdline" ] || return 1
    tr '\0' ' ' < "/proc/$1/cmdline" 2>/dev/null
}

# A process matches only when PID exists, recorded start time matches (PID-reuse
# guard), and its command line contains the owned test root.
c3_pid_matches() {
    p=$1; start=$2; marker=$3
    case "$p" in ''|*[!0-9]*) return 1 ;; esac
    [ -n "$start" ] || return 1
    now=$(c3_process_starttime "$p") || return 1
    [ "$now" = "$start" ] || return 1
    cmd=$(c3_process_cmdline "$p") || return 1
    case "$cmd" in *"$marker"*) return 0 ;; *) return 1 ;; esac
}

# Stop one process recorded under TEST_ROOT. Bounded TERM then KILL, with
# identity rechecked before each signal. Returns nonzero if identity remains.
c3_record_process() {
    name=$1; p=$2
    case "$p" in ''|*[!0-9]*) c3_err "invalid pid for $name"; return 1 ;; esac
    s=$(c3_process_starttime "$p") || { c3_err "no starttime for $name pid $p"; return 1; }
    [ -n "$s" ] || { c3_err "empty starttime for $name pid $p"; return 1; }
    printf '%s\n' "$p" > "$C3_TEST_ROOT/$name.pid" || return 1
    printf '%s\n' "$s" > "$C3_TEST_ROOT/$name.starttime" || return 1
    c3_pid_matches "$p" "$s" "$C3_TEST_ROOT" || { c3_err "$name pid $p identity mismatch"; return 1; }
    return 0
}

c3_stop_recorded_process() {
    name=$1
    pf="$C3_TEST_ROOT/$name.pid"
    sf="$C3_TEST_ROOT/$name.starttime"
    [ -f "$pf" ] || return 0
    p=$(cat "$pf" 2>/dev/null || true)
    s=$(cat "$sf" 2>/dev/null || true)
    case "$p" in ''|*[!0-9]*) c3_err "invalid pid file $pf"; return 1 ;; esac
    if ! c3_pid_matches "$p" "$s" "$C3_TEST_ROOT"; then
        c3_err "$name pid $p no longer matches recorded test process; not killed"
        return 0
    fi
    kill -TERM "$p" 2>/dev/null || true
    i=0
    while c3_pid_matches "$p" "$s" "$C3_TEST_ROOT" && [ "$i" -lt "$C3_TERM_WAIT" ]; do
        sleep 1; i=$((i+1))
    done
    if c3_pid_matches "$p" "$s" "$C3_TEST_ROOT"; then
        kill -KILL "$p" 2>/dev/null || true
        i=0
        while c3_pid_matches "$p" "$s" "$C3_TEST_ROOT" && [ "$i" -lt "$C3_KILL_WAIT" ]; do
            sleep 1; i=$((i+1))
        done
    fi
    if c3_pid_matches "$p" "$s" "$C3_TEST_ROOT"; then
        c3_err "$name pid $p did not terminate; refusing file removal"
        return 1
    fi
    return 0
}

c3_root_processes_clear() {
    found=0
    for d in /proc/[0-9]*; do
        [ -r "$d/cmdline" ] || continue
        p=${d##*/}
        cmd=$(tr '\0' ' ' < "$d/cmdline" 2>/dev/null || true)
        case "$cmd" in
            *"$C3_TEST_ROOT"*)
                echo "C3-PHYSICAL: remaining process references test root: pid=$p $cmd" >&2
                found=1
                ;;
        esac
    done
    [ "$found" = 0 ]
}

c3_owner_marker_valid() {
    root=$1
    [ -d "$root" ] && [ ! -L "$root" ] || return 1
    [ -f "$root/OWNER" ] && [ ! -L "$root/OWNER" ] || return 1
    awk '
        NR==1 && $0 == "C3_PHYSICAL_TEST_OWNER_V1" { magic=1 }
        /^token=[A-Za-z0-9._-]+$/ { tok=1 }
        END { exit !(magic && tok) }
    ' "$root/OWNER"
}

c3_owner_token_matches() {
    root=$1; token=$2
    [ -n "$token" ] || return 1
    c3_owner_marker_valid "$root" || return 1
    awk -v want="token=$token" '$0 == want { found=1 } END { exit !found }' "$root/OWNER"
}

c3_owner_runner_active() {
    root=$1
    c3_owner_marker_valid "$root" || return 1
    rp=$(awk -F= '$1 == "created_by_pid" {print $2}' "$root/OWNER" 2>/dev/null)
    rs=$(awk -F= '$1 == "runner_starttime" {print $2}' "$root/OWNER" 2>/dev/null)
    case "$rp" in ''|*[!0-9]*) return 1 ;; esac
    [ -n "$rs" ] || return 1
    [ "$(c3_process_starttime "$rp")" = "$rs" ]
}

c3_write_owner_marker() {
    root=$1; token=$2
    rs=$(c3_process_starttime "$$")
    printf 'C3_PHYSICAL_TEST_OWNER_V1\ntoken=%s\nroot=%s\ncreated_by_pid=%s\nrunner_starttime=%s\n' \
        "$token" "$C3_TEST_ROOT" "$$" "$rs" > "$root/OWNER" || return 1
    chmod 600 "$root/OWNER" 2>/dev/null || true
    return 0
}
