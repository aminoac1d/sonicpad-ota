#!/bin/bash
# E8: can the vendor main.qml load unmodified on Debian Qt 5.15 if an empty
# QtQuick.VirtualKeyboard.Plugins module shim satisfies the missing submodule?
set -uo pipefail
/src/build/sp_shell 2>/dev/null || true
if [ ! -x /src/build/sp_shell ]; then
  mkdir -p /src
  cp /tools/main.cpp /tools/CMakeLists.txt /src/
  cp /vendor/main.qml /src/main.qml
  sed -i 's|^import MyClassType 1.0.*|import "MyClassType"|' /src/main.qml
  mkdir -p /src/MyClassType
  cp /tools/MyClassType/MyClass.qml /tools/MyClassType/qmldir /src/MyClassType/
  cmake -S /src -B /src/build -DCMAKE_BUILD_TYPE=Release >/tmp/cmake.log 2>&1 || { tail -20 /tmp/cmake.log; exit 1; }
  cmake --build /src/build -j"$(nproc)" >/tmp/build.log 2>&1 || { tail -20 /tmp/build.log; exit 1; }
fi
mkdir -p /tmp/qmlmods/QtQuick/VirtualKeyboard/Plugins
printf 'module QtQuick.VirtualKeyboard.Plugins\n' > /tmp/qmlmods/QtQuick/VirtualKeyboard/Plugins/qmldir
export QML2_IMPORT_PATH=/tmp/qmlmods:/src
export SP_QML=/src/main.qml
export QT_QPA_PLATFORM=offscreen
export QTWEBENGINE_DISABLE_SANDBOX=1
export QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox --disable-gpu --single-process"
echo "== load WITH empty Plugins shim =="
timeout 60 /src/build/sp_shell 2>&1 | grep -vE "gc.statistics|qt.qml.diskcache|Qml GC" | tail -25
echo "SHELL_EXIT=${PIPESTATUS[0]}"
