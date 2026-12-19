set -u
R=/root/sp_rootfs
D="/mnt/h/Ai projects/SonicPad/artifacts/rootfs-subset"
mkdir -p "$D"
echo "=== webextras ==="
find $R \( -name "*.pak" -o -name "icudtl.dat" -o -name "*.bin" -path "*webengine*" \) 2>/dev/null | head -10
echo "=== copying ==="
mkdir -p "$D/usr/lib" "$D/usr/share"
cp -a $R/usr/lib/libQt5*.so* "$D/usr/lib/" 2>/dev/null
cp -a $R/usr/lib/libpython3.7m.so.1.0 "$D/usr/lib/" 2>/dev/null
cp -a $R/usr/lib/qt5 "$D/usr/lib/" 2>/dev/null
cp -a $R/usr/lib/libicu*.so* $R/usr/lib/libnss3.so $R/usr/lib/libnspr4.so $R/usr/lib/libsmime3.so $R/usr/lib/libnssutil3.so $R/usr/lib/libplc4.so $R/usr/lib/libplds4.so "$D/usr/lib/" 2>/dev/null
cp -a $R/usr/share/web "$D/usr/share/" 2>/dev/null
cp -a $R/usr/share/qtResource "$D/usr/share/" 2>/dev/null
mkdir -p "$D/usr/bin"
cp -a $R/usr/bin/qt-browser "$D/usr/bin/" 2>/dev/null
du -sh "$D"
echo done