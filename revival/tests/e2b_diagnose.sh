#!/bin/bash
# E2b: capture the failing startup message of the shipped qt-browser on Debian.
set -uo pipefail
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

echo "== A: eglfs, full stderr, no timeout wrapper =="
QT_QPA_PLATFORM=eglfs QT_DEBUG_PLUGINS=1 QT_LOGGING_RULES="qt.qpa.*=true" \
  /sp/usr/bin/qt-browser --no-sandbox > /tmp/a.log 2>&1
echo "rc=$?"
sed -n '1,40p' /tmp/a.log

echo
echo "== B: eglfs integration none =="
QT_QPA_PLATFORM=eglfs QT_QPA_EGLFS_INTEGRATION=none \
  /sp/usr/bin/qt-browser --no-sandbox > /tmp/b.log 2>&1
echo "rc=$?"
sed -n '1,25p' /tmp/b.log

echo
echo "== C: platform offscreen (plugin absent) =="
QT_QPA_PLATFORM=offscreen /sp/usr/bin/qt-browser --no-sandbox > /tmp/c.log 2>&1
echo "rc=$?"; sed -n '1,10p' /tmp/c.log

echo
echo "== D: -help (Qt arg parsing only) =="
QT_QPA_PLATFORM=eglfs /sp/usr/bin/qt-browser -help > /tmp/d.log 2>&1
echo "rc=$?"; sed -n '1,15p' /tmp/d.log

echo
echo "== E: does the ELF interpreter + libs load (no Qt init)? =="
LD_LIBRARY_PATH=/tmp/qtlib /sp/usr/bin/qt-browser --sp-selftest-nonexistent > /tmp/e.log 2>&1
echo "rc=$?"; sed -n '1,10p' /tmp/e.log
