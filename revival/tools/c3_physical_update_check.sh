#!/bin/sh
# Read-only update-safety classification for the Phase 0C-4 physical runner.
#
# Exit 0: no updater and only the verified passive vendor
#         /sbin/swupdate-progress -w watcher may be present.
# Exit 1: an active updater/wrapper or pending update transition is present.
# Exit 2: the update state is ambiguous or cannot be read safely.
#
# Optional arguments are for offline regression tests only. Production callers
# use the defaults; no environment variable can override these paths.
set -u

PROC_ROOT=${1:-/proc}
WATCHER_EXE=${2:-/sbin/swupdate-progress}
FW_PRINTENV=${3:-/sbin/fw_printenv}
STATE_DIR=${4:-/tmp}

active() { echo "ACTIVE: $*"; exit 1; }
ambiguous() { echo "AMBIGUOUS: $*"; exit 2; }

[ -d "$PROC_ROOT" ] && [ -r "$PROC_ROOT" ] || \
    ambiguous "process root unreadable: $PROC_ROOT"
[ -d "$STATE_DIR" ] && [ -r "$STATE_DIR" ] || \
    ambiguous "update state directory unreadable: $STATE_DIR"

# A pending update writes one of these transient state files. Their mere
# presence is enough to refuse; no update file is modified or removed.
for f in "$STATE_DIR/upgrade.json" "$STATE_DIR/swupdate_param_file"; do
    if [ -e "$f" ] || [ -L "$f" ]; then
        active "pending update state file present: $f"
    fi
done

# Read the vendor firmware environment in one read-only operation. Unset U-Boot
# variables are absent from this listing; a failed/unreadable listing is not
# treated as empty.
[ -x "$FW_PRINTENV" ] || ambiguous "firmware environment reader missing or not executable: $FW_PRINTENV"
envout=$("$FW_PRINTENV" 2>/dev/null) || ambiguous "cannot read firmware environment"
[ -n "$envout" ] || ambiguous "firmware environment output is empty"
case "$envout" in
    *=*) ;;
    *) ambiguous "firmware environment output is not key=value data" ;;
esac
for key in swu_mode swu_software swu_param swu_next; do
    val=$(printf '%s\n' "$envout" | awk -F= -v k="$key" '
        $1 == k { sub(/^[^=]*=/, ""); print; exit }
    ')
    if [ -n "$val" ]; then
        active "pending or active firmware update state: $key is set"
    fi
done

# Scan /proc directly. A process is candidate when its comm, executable
# identity, or command line refers to an update mechanism. Only the exact
# vendor watcher executable with the exact single argument -w is passive.
# Unreadable candidate identity/arguments are ambiguous, not safe.
count=0
passive_seen=0
for d in "$PROC_ROOT"/[0-9]*; do
    [ -d "$d" ] || continue
    count=$((count + 1))
    pid=${d##*/}

    # This check process itself carries the watcher path in its arguments
    # (/proc /sbin/swupdate-progress ...); it can never be an updater.
    if [ "$pid" = "$$" ]; then
        continue
    fi

    comm=""
    [ -r "$d/comm" ] && comm=$(cat "$d/comm" 2>/dev/null)

    cmd=""
    cmd_ok=0
    if [ -r "$d/cmdline" ]; then
        if cmd=$(tr '\0' ' ' < "$d/cmdline" 2>/dev/null); then
            cmd_ok=1
        fi
    fi
    cmd_trim=${cmd% }

    exe=""
    exe_ok=0
    if [ -L "$d/exe" ]; then
        if exe=$(readlink "$d/exe" 2>/dev/null); then
            exe_ok=1
        fi
    fi

    candidate=0
    case "$comm" in *swupdate*|*ota-burn*|*sysupgrade*) candidate=1 ;; esac
    case "$cmd" in *swupdate*|*ota-burn*|*sysupgrade*) candidate=1 ;; esac
    case "$exe" in *swupdate*|*ota-burn*|*sysupgrade*) candidate=1 ;; esac
    [ "$candidate" = 1 ] || continue

    [ "$cmd_ok" = 1 ] || ambiguous "update-related process $pid has unreadable command line"
    [ "$exe_ok" = 1 ] && [ -n "$exe" ] || \
        ambiguous "update-related process $pid has unreadable executable identity"

    exe_base=${exe##*/}
    if [ "$exe_base" = "swupdate-progress" ]; then
        if [ "$exe" = "$WATCHER_EXE" ] && [ "$cmd_trim" = "$WATCHER_EXE -w" ]; then
            passive_seen=1
            continue
        fi
        active "unrecognized or active swupdate-progress invocation: pid=$pid exe=$exe cmd=$cmd_trim"
    fi

    case "$exe_base" in
        swupdate|swupdate-client|swupdate_cmd.sh|swupdate_cmd_ab.sh|ota-burnboot0|ota-burnuboot|sysupgrade)
            active "active update executable: pid=$pid exe=$exe cmd=$cmd_trim"
            ;;
    esac

    case "$cmd_trim" in
        *swupdate*|*ota-burn*|*sysupgrade*)
            case "$cmd_trim" in
                *swupdate-progress*) ;;
                *) active "active update wrapper or updater: pid=$pid exe=$exe cmd=$cmd_trim" ;;
            esac
            ;;
    esac

    # The process was classified as update-related by comm or exe, but its
    # executable/arguments did not establish either the exact passive watcher
    # or a recognized active updater. Refuse rather than guess.
    ambiguous "update-related process $pid could not be classified safely"
done

[ "$count" -gt 0 ] || ambiguous "no process entries readable under $PROC_ROOT"

if [ "$passive_seen" = 1 ]; then
    echo "SAFE: no active update; verified passive vendor $WATCHER_EXE -w watcher present"
else
    echo "SAFE: no active update or update-related process"
fi
exit 0
