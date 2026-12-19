#!/bin/bash
# E1 (Debian 12 x86_64): build a Debian-native Qt WebEngine shell and load the
# vendor's main.qml (V1.0.6.54.20). Proves the original Creality QML UI is
# recompileable on Debian with distro Qt 5.15.
set -euo pipefail

echo "== os =="; head -2 /etc/os-release
echo "== installing distro Qt 5.15 dev + QML modules =="
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  build-essential cmake pkg-config \
  qtbase5-dev qtdeclarative5-dev qtwebengine5-dev qtquickcontrols2-5-dev \
  qml-module-qtquick2 qml-module-qtquick-controls qml-module-qtquick-controls2 qml-module-qtquick-window2 \
  qml-module-qtwebengine qml-module-qtwebchannel \
  qml-module-qtquick-virtualkeyboard qtvirtualkeyboard-plugin qml-module-qt-labs-folderlistmodel qml-module-qtquick-layouts \
  libqt5svg5 fonts-dejavu-core >/dev/null 2>&1
echo "installed qmake: $(qmake -query QT_VERSION 2>/dev/null || echo missing)"

echo "== copy vendor main.qml =="
mkdir -p /src
cp /vendor/main.qml /src/main.qml
# The only edit: the proprietary C++ module import is replaced by the local stub
# module with the identical QML surface (no behavioural change for loading).
sed -i 's|^import MyClassType 1.0.*|import "MyClassType"|' /src/main.qml
grep -n "MyClassType" /src/main.qml || true
mkdir -p /src/MyClassType
cp /tools/MyClassType/MyClass.qml /tools/MyClassType/qmldir /src/MyClassType/
cp /tools/main.cpp /tools/CMakeLists.txt /src/

echo "== build (Debian Qt 5.15 + QtWebEngine) =="
cmake -S /src -B /src/build -DCMAKE_BUILD_TYPE=Release >/tmp/cmake.log 2>&1 || { tail -30 /tmp/cmake.log; exit 1; }
cmake --build /src/build -j"$(nproc)" >/tmp/build.log 2>&1 || { tail -40 /tmp/build.log; exit 1; }
ls -la /src/build/sp_shell

echo "== run (offscreen, no GPU) =="
export SP_QML=/src/main.qml
export QT_QPA_PLATFORM=offscreen
export QTWEBENGINE_DISABLE_SANDBOX=1
export QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox --disable-gpu --disable-software-rasterizer"
export QML2_IMPORT_PATH=/src
set +e
timeout 60 /src/build/sp_shell 2>&1 | tail -25
rc=${PIPESTATUS[0]}
set -e
echo "SHELL_EXIT=$rc"
