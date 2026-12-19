#!/bin/bash
# Run the portable shell under Xvfb with software GL and grab a screenshot.
set -uo pipefail
MODE="${1:-gl}"
Xvfb :99 -screen 0 1024x600x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
XVFB=$!
sleep 1
export DISPLAY=:99
export QML2_IMPORT_PATH=/qmlstubs
export SP_QML=/vendor/main.qml
export QTWEBENGINE_DISABLE_SANDBOX=1
export LIBGL_ALWAYS_SOFTWARE=1
export QT_QPA_PLATFORM=xcb
if [ "$MODE" = "software" ]; then
  export QT_QUICK_BACKEND=software
  export QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox --disable-gpu"
else
  export QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox"
fi
export SP_SHOT=/out/shell.png
export SP_SHOT_DELAY_MS=12000
export SP_AUTO_QUIT_MS=16000
export SP_SHOT_ONLY=1
echo "== MODE=$MODE =="
timeout 40 /build/sp_shell 2>&1 | grep -vE "gc.statistics|qt.qml.diskcache|Qml GC|QStandardPaths" | tail -40
echo "SHELL_EXIT=${PIPESTATUS[0]}"
kill $XVFB 2>/dev/null
