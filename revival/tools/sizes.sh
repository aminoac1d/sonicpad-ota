set -u
R=/root/sp_rootfs
echo "=== sizes ==="
du -sh $R/usr/lib/qt5 $R/usr/lib/libQt5WebEngineCore.so.5.12.9 2>/dev/null
du -ch $R/usr/lib/libQt5*.so.5.12.9 2>/dev/null | tail -1
du -sh $R/usr/share/klipper-brain/CrealityPrint $R/usr/share/fluidd-pad $R/usr/share/creality-env 2>/dev/null
echo "=== webengine resources ==="
ls $R/usr/lib/qt5/resources 2>/dev/null | head
ls $R/usr/lib/qt5/translations 2>/dev/null | head -3
echo "=== qt webengine runtime deps ==="
ls $R/usr/lib | grep -iE "nss|nspr|icu" | head -10