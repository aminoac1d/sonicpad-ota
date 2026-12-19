#!/bin/bash
# E1c (Debian 12 x86_64, prepared image with Qt 5.15.8 + QtWebEngine):
#   1) build the shell against Debian Qt
#   2) load the vendor main.qml UNMODIFIED except the proprietary MyClassType import
#   3) if the distro virtual-keyboard packaging blocks it, load a copy that only
#      drops the on-screen keyboard overlay, keeping every other line unchanged.
set -uo pipefail

mk_src() {
  mkdir -p /src
  cp /tools/main.cpp /tools/CMakeLists.txt /src/
  cp /vendor/main.qml /src/main.qml
  sed -i 's|^import MyClassType 1.0.*|import "MyClassType"|' /src/main.qml
  mkdir -p /src/MyClassType
  cp "/tools/MyClassType/MyClass.qml" "/tools/MyClassType/qmldir" /src/MyClassType/
}

echo "== build against Debian Qt =="
mk_src
cmake -S /src -B /src/build -DCMAKE_BUILD_TYPE=Release >/tmp/cmake.log 2>&1 || { tail -20 /tmp/cmake.log; exit 1; }
cmake --build /src/build -j"$(nproc)" >/tmp/build.log 2>&1 || { tail -30 /tmp/build.log; exit 1; }
echo "binary: $(ls -l /src/build/sp_shell | awk '{print $5}') bytes; Qt $(qmake -query QT_VERSION)"

run_qml() {
  local qml="$1"; shift
  echo
  echo "---- loading $qml ----"
  SP_QML="$qml" QT_QPA_PLATFORM=offscreen QML2_IMPORT_PATH=/src \
  QTWEBENGINE_DISABLE_SANDBOX=1 QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox --disable-gpu --single-process" \
  QT_LOGGING_RULES="qt.qml.*=true" timeout 90 /src/build/sp_shell "$@" 2>&1 | tail -22
  echo "SHELL_EXIT=${PIPESTATUS[0]}"
}

run_qml /src/main.qml

# Variant: remove only the InputPanel overlay and the VK imports; every other
# line of the vendor QML is preserved byte for byte.
python3 - <<'PY'
src = open('/src/main.qml', encoding='utf-8').read().splitlines()
out, i = [], 0
removed = 0
while i < len(src):
    ln = src[i]
    if ln.strip().startswith('import QtQuick.VirtualKeyboard'):
        removed += 1; i += 1; continue
    if ln.lstrip().startswith('InputPanel'):
        out.append('    Item { id: keyboard; property bool active: false }')
        i += 1
        while i < len(src) and src[i].rstrip() != '    }':
            i += 1
        if i < len(src):
            i += 1
        continue
    out.append(ln); i += 1
open('/src/main.vkless.qml', 'w', encoding='utf-8').write('\n'.join(out) + '\n')
print(f"variant written: {len(out)} lines (removed {removed} imports)")
PY

run_qml /src/main.vkless.qml
