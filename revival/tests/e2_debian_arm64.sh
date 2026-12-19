#!/bin/bash
# E2 (Debian 12 arm64 under qemu): can the shipped aarch64 qt-browser execute
# on distro Debian with the vendor Qt 5.12 bundle? Distro runtime libs are
# installed; Qt 5.12.9 WebEngine comes from the firmware rootfs.
set -uo pipefail
export DEBIAN_FRONTEND=noninteractive
echo "== os =="; head -2 /etc/os-release
echo "== distro runtime deps =="
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  libgles2 libnss3 libexpat1 libfontconfig1 libasound2 libdbus-1-3 \
  libfreetype6 libharfbuzz0b libpng16-16 libjpeg62-turbo libxcursor1 \
  libxrandr2 libxcomposite1 libxi6 libxtst6 libxdamage1 libxfixes3 \
  libgbm1 libdrm2 libegl1 >/dev/null 2>&1
echo "installed"

cp -r /sp/usr/lib /tmp/qtlib
cd /tmp/qtlib
for f in *.so.*.*.*; do
  [ -e "$f" ] || continue
  base=${f%%.so.*}; ver=${f#*.so.}; major=${ver%%.*}
  ln -sf "$f" "$base.so.$major"
  ln -sf "$f" "$base.so"
done

export LD_LIBRARY_PATH=/tmp/qtlib
export QT_PLUGIN_PATH=/sp/usr/lib/qt5/plugins
export QML2_IMPORT_PATH=/sp/usr/lib/qt5/qml

echo "== unresolved after distro deps =="
ldd /sp/usr/bin/qt-browser 2>&1 | grep "not found" || echo "(none)"

echo "== attempt: offscreen =="
QT_QPA_PLATFORM=offscreen timeout 30 /sp/usr/bin/qt-browser --version 2>&1 | head -6
echo "rc=$?"

echo "== attempt: eglfs (the shipped platform plugin) =="
QT_QPA_PLATFORM=eglfs QT_QPA_EGLFS_INTEGRATION=none timeout 30 /sp/usr/bin/qt-browser --no-sandbox 2>&1 | head -8
echo "rc=$?"

echo "== attempt: minimal (plugin not shipped) =="
QT_QPA_PLATFORM=minimal timeout 30 /sp/usr/bin/qt-browser --version 2>&1 | head -4
echo "rc=$?"
