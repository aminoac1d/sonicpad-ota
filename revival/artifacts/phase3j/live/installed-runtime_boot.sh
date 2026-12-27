#!/bin/sh
# Prepare the versioned runtime release before Klipper/Moonraker services start.
# Runs synchronously from /etc/init.d/sonicpad-runtime at START=54.
set -u
umask 022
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

# Vendor services (nginx "user root", gunicorn/runserver, Klipper and
# Moonraker) run as root. Data directories stay readable/traversable for any
# future unprivileged reader but are never world-writable. Refuse symlinked
# directories so a chmod cannot be redirected outside the data tree; chmod is
# applied to directory entries only and never recursively to user files.
secure_dir() {
    secure_target="$1"
    [ ! -L "$secure_target" ] || fail "refusing symlinked data directory: $secure_target"
    mkdir -p "$secure_target" || fail "cannot create $secure_target"
    chmod 0755 "$secure_target" || fail "cannot secure permissions on $secure_target"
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

secure_dir "$ROOT"
for d in releases updates state work; do
    secure_dir "$ROOT/$d"
done
LOG="$ROOT/state/runtime_boot.log"
rm -f "$READY" 2>/dev/null || true

# Preserve the stock Creality data layout used by the original UI/Django and
# by the compatibility path mapping in the Klipper/Moonraker release.
for d in printer_config printer_config2 printer_config3 printer_config4 \
         printer_logs printer_logs2 printer_logs3 printer_logs4; do
    secure_dir "$UDISK/$d"
done
secure_dir "$UDISK/.crealityprint"
for d in upload video snapshot; do
    secure_dir "$UDISK/.crealityprint/$d"
done
secure_dir "$UDISK/.sonicpad_moonraker"
for d in slot1 slot2 slot3 slot4; do
    secure_dir "$UDISK/.sonicpad_moonraker/$d"
    secure_dir "$UDISK/.sonicpad_moonraker/$d/database"
done
# /mnt/UDISK itself is the pre-existing data-partition mount point (stock 1777).
# It is intentionally not chmodded here: it is not a runtime-created data
# directory, and every vendor service that writes to it runs as root.
if [ ! -e /root/gcode_files ]; then
    ln -s /mnt/UDISK/.crealityprint/upload /root/gcode_files 2>/dev/null || true
fi

# phase3g-virtual-sdcard-reconcile:start
# Keep all four slots' virtual_sdcard path aligned with the Creality upload root.
if [ -x "$PY" ] && [ -f /usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py ]; then
    "$PY" /usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py apply --root / --udisk /mnt/UDISK --quiet >/dev/null 2>&1 || log "WARNING: virtual_sdcard path reconcile failed"
fi
# phase3g-virtual-sdcard-reconcile:end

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

# rc7-transactional-activation:start
# Activate this rootfs's seed release through the anchored trial journal.
# boot-activate is a no-op when the seed is already active.  A release that
# previously failed its trial is not retried on every boot.  Older fallback
# slots without this manager capability keep their legacy seed behavior.
if "$PY" "$MANAGER" boot-activate --help >/dev/null 2>&1; then
    if ! "$PY" "$MANAGER" boot-activate --root "$ROOT" --version "$SEED_VERSION" >> "$LOG" 2>&1; then
        fail "transactional runtime activation failed for $SEED_VERSION"
    fi
fi
BOOT_ACTIVE=$(readlink "$ROOT/current" 2>/dev/null || true)
BOOT_ACTIVE_VERSION=${BOOT_ACTIVE#releases/}
case "$BOOT_ACTIVE_VERSION" in
    ""|*/*|releases) fail "active runtime pointer is invalid: $BOOT_ACTIVE" ;;
esac
if [ ! -x "$ROOT/current/python/bin/python3.12" ] || [ ! -f "$ROOT/current/.phase3.json" ]; then
    fail "active release is not usable: $BOOT_ACTIVE"
fi
if ! "$PY" "$MANAGER" verify --root "$ROOT" --version "$BOOT_ACTIVE_VERSION" >> "$LOG" 2>&1; then
    fail "active release verification failed: $BOOT_ACTIVE"
fi
# rc7-transactional-activation:end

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

# phase3j-bootguide-compat:start
# Reconcile/validate configured printer slots before Klipper starts.
if [ -r /usr/lib/sonicpad/phase3j_bootguide_compat.py ] && [ -x "$PY" ]; then
    "$PY" /usr/lib/sonicpad/phase3j_bootguide_compat.py --root / --udisk /mnt/UDISK reconcile-all >> "$LOG" 2>&1 || log "WARNING: BootGuide preset compatibility reconcile reported an error"
fi
# phase3j-bootguide-compat:end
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
