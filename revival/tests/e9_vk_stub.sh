#!/bin/bash
# E9: load the vendor main.qml unchanged (except the MyClassType import line,
# which is local) while a QML import-path shim replaces the Debian-broken
# QtQuick.VirtualKeyboard module. Tests whether the InputPanel blocker can be
# removed without editing the vendor QML.
set -uo pipefail
mkdir -p /src
cp /tools/main.cpp /tools/CMakeLists.txt /src/
cp /vendor/main.qml /src/main.qml
sed -i 's|^import MyClassType 1.0.*|import "MyClassType"|' /src/main.qml
mkdir -p /src/MyClassType
cp /tools/MyClassType/MyClass.qml /tools/MyClassType/qmldir /src/MyClassType/
cmake -S /src -B /src/build -DCMAKE_BUILD_TYPE=Release >/tmp/cmake.log 2>&1 || { tail -20 /tmp/cmake.log; exit 1; }
cmake --build /src/build -j"$(nproc)" >/tmp/build.log 2>&1 || { tail -20 /tmp/build.log; exit 1; }
export QML2_IMPORT_PATH=/qmlstubs
export SP_QML=/src/main.qml
export QT_QPA_PLATFORM=offscreen
export QTWEBENGINE_DISABLE_SANDBOX=1
export QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox --disable-gpu --single-process"
echo "== vendor main.qml with VK stub import path =="
timeout 90 /src/build/sp_shell 2>&1 | grep -vE "gc.statistics|qt.qml.diskcache|Qml GC|QStandardPaths" | tail -30
echo "SHELL_EXIT=${PIPESTATUS[0]}"
