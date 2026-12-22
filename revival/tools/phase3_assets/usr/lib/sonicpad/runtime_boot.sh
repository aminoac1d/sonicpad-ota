#!/bin/sh
# Prepare the versioned runtime release before Klipper/Moonraker services start.
# Runs synchronously from /etc/init.d/sonicpad-runtime at START=54.
set -u
ROOT=/mnt/UDISK/sonicpad
UDISK=/mnt/UDISK
SEED_DIR=/usr/share/sonicpad-runtime
PY=/usr/bin/python3.7
MANAGER=/usr/lib/sonicpad/phase3_runtime_manager.py
MIGRATOR=/usr/lib/sonicpad/legacy_moonraker_migration.py
READY="$ROOT/state/runtime-ready"
LOG=""

log() {
    echo "sonicpad-runtime: $*" >&2
    if [ -n "$LOG" ]; then
        echo "sonicpad-runtime: $*" >> "$LOG" 2>/dev/null || true
    fi
}

fail() {
    log "ERROR: $*"
    rm -f "$READY" 2>/dev/null || true
    exit 1
}

udisk_mounted() {
    awk '$2 == "/mnt/UDISK" { found=1 } END { exit(found ? 0 : 1) }' /proc/mounts 2>/dev/null
}

# Bounded wait for the data partition before touching the root filesystem.
i=0
while [ "$i" -lt "${SONICPAD_UDISK_WAIT_SECONDS:-30}" ]; do
    udisk_mounted && break
    sleep 1
    i=$((i + 1))
done
udisk_mounted || fail "UDISK is not mounted at /mnt/UDISK"

PROBE="$UDISK/.sonicpad-write-probe.$$"
if ! ( : > "$PROBE" ) 2>/dev/null; then
    fail "UDISK is not writable"
fi
rm -f "$PROBE" 2>/dev/null || true

FREE_KB=$(df -Pk "$UDISK" 2>/dev/null | awk 'NR == 2 { print $4 }')
if [ -z "$FREE_KB" ]; then
    fail "unable to read UDISK free space"
fi
MIN_FREE_KB="${SONICPAD_MIN_FREE_KB:-450000}"
if [ "$FREE_KB" -lt "$MIN_FREE_KB" ]; then
    fail "insufficient UDISK free space: ${FREE_KB} KiB < ${MIN_FREE_KB} KiB"
fi

mkdir -p "$ROOT/releases" "$ROOT/updates" "$ROOT/state" "$ROOT/work" || fail "cannot create runtime directories"
LOG="$ROOT/state/runtime_boot.log"
rm -f "$READY" 2>/dev/null || true

# Preserve the stock Creality data layout used by the original UI/Django and
# by the compatibility path mapping in the Klipper/Moonraker release.
for d in printer_config printer_config2 printer_config3 printer_config4 \
         printer_logs printer_logs2 printer_logs3 printer_logs4; do
    mkdir -p "/mnt/UDISK/$d" || fail "cannot create /mnt/UDISK/$d"
    chmod 0777 "/mnt/UDISK/$d" 2>/dev/null || true
done
for d in upload video snapshot; do
    mkdir -p "/mnt/UDISK/.crealityprint/$d" || fail "cannot create /mnt/UDISK/.crealityprint/$d"
    chmod 0777 "/mnt/UDISK/.crealityprint/$d" 2>/dev/null || true
done
for d in slot1 slot2 slot3 slot4; do
    mkdir -p "/mnt/UDISK/.sonicpad_moonraker/$d/database" || fail "cannot create Moonraker data directory $d"
done
if [ ! -e /root/gcode_files ]; then
    ln -s /mnt/UDISK/.crealityprint/upload /root/gcode_files 2>/dev/null || true
fi

SEED=""
for f in "$SEED_DIR"/sonicpad-release-*.tar.gz; do
    if [ -f "$f" ]; then
        SEED="$f"
        break
    fi
done
[ -n "$SEED" ] || fail "seed archive missing"
SEED_SHA_FILE="$SEED.sha256"
[ -r "$SEED_SHA_FILE" ] || fail "seed checksum file missing"
SEED_VERSION=${SEED##*/sonicpad-release-}
SEED_VERSION=${SEED_VERSION%.tar.gz}
case "$SEED_VERSION" in
    ""|*/*) fail "invalid seed version" ;;
esac
EXPECTED=$(cat "$SEED_SHA_FILE" 2>/dev/null | tr -d ' \r\n')
ACTUAL=$(sha256sum "$SEED" 2>/dev/null | awk '{ print $1 }')
if [ -z "$EXPECTED" ] || [ "$EXPECTED" != "$ACTUAL" ]; then
    fail "seed archive checksum mismatch"
fi
if [ ! -x "$PY" ] || [ ! -r "$MANAGER" ]; then
    fail "vendor Python or release manager missing"
fi

attempt=0
seed_ok=0
while [ "$attempt" -lt 3 ]; do
    if "$PY" "$MANAGER" seed --root "$ROOT" --archive "$SEED" \
            --version "$SEED_VERSION" --sha256 "$EXPECTED" >> "$LOG" 2>&1; then
        seed_ok=1
        break
    fi
    attempt=$((attempt + 1))
    log "seed/verify attempt $attempt failed"
    sleep 2
done
[ "$seed_ok" = "1" ] || fail "release seed/verification failed after 3 attempts"
if [ ! -e "$ROOT/current/python/bin/python3.12" ] || [ ! -f "$ROOT/current/.phase3.json" ]; then
    fail "release seed completed but current is not usable"
fi
if ! "$PY" "$MANAGER" verify --root "$ROOT" --version "$SEED_VERSION" >> "$LOG" 2>&1; then
    fail "staged release verification failed"
fi

# Resolve modern Moonraker config warnings in existing user configs with
# backups and preserve every unrelated setting.
CONFIG_MIGRATOR=/usr/lib/sonicpad/moonraker_config.py
if [ -r "$CONFIG_MIGRATOR" ]; then
    "$PY" "$CONFIG_MIGRATOR" --udisk "$UDISK" --state-dir "$ROOT/state" >> "$LOG" 2>&1 \
        || log "WARNING: Moonraker config migration reported an error"
fi

# Migrate legacy Creality LMDB history into per-instance modern databases.
# The original LMDB folders are never modified; failures are recorded and
# reported without deleting user data.
if [ -r "$MIGRATOR" ]; then
    if "$PY" "$MIGRATOR" --udisk "$UDISK" --moonraker-data "$UDISK/.sonicpad_moonraker" >> "$LOG" 2>&1; then
        log "legacy Moonraker migration completed"
    else
        log "WARNING: legacy Moonraker migration reported an error; original databases were preserved"
    fi
else
    log "WARNING: legacy Moonraker migration helper missing"
fi

CURRENT=$(readlink "$ROOT/current" 2>/dev/null || true)
TMP="$ROOT/state/.runtime-ready.$$"
{
    echo "release=$CURRENT"
    echo "seed_version=$SEED_VERSION"
    echo "time=$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || true)"
} > "$TMP" 2>/dev/null || fail "cannot write runtime-ready marker"
mv -f "$TMP" "$READY" || fail "cannot publish runtime-ready marker"
log "runtime release ready: $CURRENT"
exit 0
