set -u
R=/root/sp_rootfs
echo "=== CrealityPrint version ==="
cat $R/usr/share/klipper-brain/CrealityPrint/version 2>/dev/null; echo
echo "=== UI components (size / sha256) ==="
for p in usr/bin/qt-browser usr/share/web/pad/main.qml usr/share/fluidd-pad/index.html usr/share/fluidd/index.html usr/share/klipper-brain/CrealityPrint/manage.py; do
  f="$R/$p"
  if [ -e "$f" ]; then
    s=$(stat -c%s "$f"); h=$(sha256sum "$f" | cut -d' ' -f1)
    printf "%-52s %10s %s\n" "$p" "$s" "$h"
  else
    echo "absent  $p"
  fi
done
echo "=== web/pad ==="
ls -la "$R/usr/share/web/pad" 2>/dev/null | head -10
echo "=== CrealityPrint top ==="
ls "$R/usr/share/klipper-brain/CrealityPrint" 2>/dev/null | head -25
echo "=== .so count ==="
find "$R/usr/share/klipper-brain/CrealityPrint" -name "*.cpython-37.so" 2>/dev/null | wc -l
echo "=== qml modules ==="
ls "$R/usr/lib/qt5/qml" 2>/dev/null | head -12
echo "=== libpython ==="
ls -la "$R/usr/lib/libpython3.7m.so.1.0" 2>/dev/null
echo "=== os identity ==="
cat "$R/etc/openwrt_release" 2>/dev/null | head -3
cat "$R/etc/os-release" 2>/dev/null | head -4
echo "=== qt version marker ==="
ls "$R/usr/lib" | grep -c "libQt5"