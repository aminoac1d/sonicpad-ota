#!/bin/bash
# Build the portable Qt shell (Debian Qt 5.15) and smoke-test it against the
# UNMODIFIED vendor main.qml. The MyClass QML type is implemented in C++ by
# this shell; QtQuick.VirtualKeyboard stubs are supplied via the import path.
set -uo pipefail
cmake -S /src -B /build -DCMAKE_BUILD_TYPE=Release >/tmp/cmake.log 2>&1 || { tail -40 /tmp/cmake.log; exit 1; }
cmake --build /build -j"$(nproc)" >/tmp/build.log 2>&1 || { tail -40 /tmp/build.log; exit 1; }
ls -l /build/sp_shell

export QML2_IMPORT_PATH=/qmlstubs
export SP_QML=/vendor/main.qml
export QT_QPA_PLATFORM=offscreen
export QTWEBENGINE_DISABLE_SANDBOX=1
export QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox --disable-gpu --single-process"
export SP_AUTO_QUIT_MS=8000
echo "== run with UNMODIFIED vendor main.qml + compiled MyClass =="
timeout 60 /build/sp_shell 2>&1 | grep -vE "gc.statistics|qt.qml.diskcache|Qml GC|QStandardPaths" | tail -35
echo "SHELL_EXIT=${PIPESTATUS[0]}"
