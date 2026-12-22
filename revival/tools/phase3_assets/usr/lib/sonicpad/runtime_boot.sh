#!/bin/sh
# Prepare the versioned runtime release before Klipper/Moonraker services start.
# Runs synchronously from /etc/init.d/sonicpad-runtime at START=54.
set -u
ROOT=/mnt/UDISK/sonicpad
SEED=/usr/share/sonicpad-runtime/sonicpad-release-rc1.tar.gz
SEED_SHA_FILE=/usr/share/sonicpad-runtime/sonicpad-release-rc1.tar.gz.sha256
PY=/usr/bin/python3.7
MANAGER=/usr/lib/sonicpad/phase3_runtime_manager.py
LOG="$ROOT/state/runtime_boot.log"

mkdir -p /mnt/UDISK "$ROOT/releases" "$ROOT/updates" "$ROOT/state" "$ROOT/work" || exit 1
# Preserve the stock Creality data layout used by the original UI/Django and
# by the compatibility path mapping in the Klipper/Moonraker release.
for d in printer_config printer_config2 printer_config3 printer_config4 \
         printer_logs printer_logs2 printer_logs3 printer_logs4; do
    mkdir -p "/mnt/UDISK/$d" || exit 1
    chmod 0777 "/mnt/UDISK/$d" 2>/dev/null || true
done
for d in upload video snapshot; do
    mkdir -p "/mnt/UDISK/.crealityprint/$d" || exit 1
    chmod 0777 "/mnt/UDISK/.crealityprint/$d" 2>/dev/null || true
done
if [ ! -e /root/gcode_files ]; then
    ln -s /mnt/UDISK/.crealityprint/upload /root/gcode_files 2>/dev/null || true
fi
log() {
    echo "sonicpad-runtime: $*" >> "$LOG" 2>/dev/null || true
    echo "sonicpad-runtime: $*"
}

if [ ! -r "$SEED" ] || [ ! -r "$SEED_SHA_FILE" ]; then
    log "seed archive or checksum file missing"
    exit 1
fi
EXPECTED=$(cat "$SEED_SHA_FILE" 2>/dev/null | tr -d ' \r\n')
ACTUAL=$(sha256sum "$SEED" 2>/dev/null | awk '{print $1}')
if [ -z "$EXPECTED" ] || [ "$EXPECTED" != "$ACTUAL" ]; then
    log "seed archive checksum mismatch"
    exit 1
fi
if [ ! -x "$PY" ] || [ ! -r "$MANAGER" ]; then
    log "vendor Python or release manager missing"
    exit 1
fi
if "$PY" "$MANAGER" seed --root "$ROOT" --archive "$SEED" --version rc1 --sha256 "$EXPECTED" >> "$LOG" 2>&1; then
    if [ ! -e "$ROOT/current/python/bin/python3.12" ] || [ ! -f "$ROOT/current/.phase3.json" ]; then
        log "release seed completed but current is not usable"
        exit 1
    fi
    log "runtime release ready: $(readlink "$ROOT/current" 2>/dev/null)"
    exit 0
fi
log "release seed/verification failed"
exit 1
