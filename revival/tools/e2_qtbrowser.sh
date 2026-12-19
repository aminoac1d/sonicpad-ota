set -e
cp -r /sp/usr/lib /tmp/qtlib
cd /tmp/qtlib
for f in *.so.*.*.*; do
  [ -e "$f" ] || continue
  base=${f%%.so.*}; ver=${f#*.so.}; major=${ver%%.*}
  ln -sf "$f" "$base.so.$major"
  ln -sf "$f" "$base.so"
done
echo "=== ldd ==="
LD_LIBRARY_PATH=/tmp/qtlib ldd /sp/usr/bin/qt-browser 2>&1 | grep -E "not found|Qt5" | head -20
echo "=== run: default platform (no eglfs device) ==="
LD_LIBRARY_PATH=/tmp/qtlib QT_PLUGIN_PATH=/sp/usr/lib/qt5/plugins QT_QPA_PLATFORM=offscreen /sp/usr/bin/qt-browser --version 2>&1 | head -5 || echo "exit=$?"
echo "=== run: eglfs ==="
LD_LIBRARY_PATH=/tmp/qtlib QT_PLUGIN_PATH=/sp/usr/lib/qt5/plugins QT_QPA_PLATFORM=eglfs /sp/usr/bin/qt-browser --no-sandbox 2>&1 | head -8 || echo "exit=$?"