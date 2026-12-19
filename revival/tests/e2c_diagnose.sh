#!/bin/bash
# E2c: qt-browser startup on Debian arm64 with distro GL/NSS/etc deps present.
set -uo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  libgles2 libnss3 libexpat1 libfontconfig1 libasound2 libdbus-1-3 \
  libfreetype6 libharfbuzz0b libpng16-16 libjpeg62-turbo libxcursor1 \
  libxrandr2 libxcomposite1 libxi6 libxtst6 libxdamage1 libxfixes3 \
  libgbm1 libdrm2 libegl1 >/dev/null 2>&1
cp -r /sp/usr/lib /tmp/qtlib
cd /tmp/qtlib
for f in *.so.*.*.*; do
  [ -e "$f" ] || continue
  base=${f%%.so.*}; ver=${f#*.so.}; major=${ver%%.*}
  ln -sf "$f" "$base.so.$major"; ln -sf "$f" "$base.so"
done
export LD_LIBRARY_PATH=/tmp/qtlib
export QT_PLUGIN_PATH=/sp/usr/lib/qt5/plugins
export QML2_IMPORT_PATH=/sp/usr/lib/qt5/qml

echo "== unresolved =="
ldd /sp/usr/bin/qt-browser 2>&1 | grep "not found" || echo "(none)"

echo
echo "== eglfs startup, full log =="
QT_QPA_PLATFORM=eglfs QT_QPA_EGLFS_INTEGRATION=none QT_LOGGING_RULES="qt.qpa.egl*=true" \
  /sp/usr/bin/qt-browser --no-sandbox > /tmp/a.log 2>&1
echo "rc=$?"
sed -n '1,30p' /tmp/a.log

echo
echo "== offscreen startup (no such plugin shipped by vendor) =="
QT_QPA_PLATFORM=offscreen /sp/usr/bin/qt-browser --no-sandbox > /tmp/b.log 2>&1
echo "rc=$?"; sed -n '1,12p' /tmp/b.log
