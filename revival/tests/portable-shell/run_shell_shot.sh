#!/bin/bash
# Run the experimental shell for a screenshot inside the UI container.
set -u
export DISPLAY=:99
export QML2_IMPORT_PATH=/qmlstubs
export SP_QML=/sp/usr/share/web/pad/main.qml
export QT_QPA_PLATFORM=xcb
export QTWEBENGINE_DISABLE_SANDBOX=1
export LIBGL_ALWAYS_SOFTWARE=1
export QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox"
export SP_UDISK=/mnt/UDISK
export QTWEBENGINE_REMOTE_DEBUGGING=127.0.0.1:9222
export SP_SHOT="${SP_SHOT:-/out/ui-shell.png}"
export SP_SHOT_DELAY_MS="${SP_SHOT_DELAY_MS:-14000}"
export SP_AUTO_QUIT_MS="${SP_AUTO_QUIT_MS:-22000}"
exec /build/sp_shell
