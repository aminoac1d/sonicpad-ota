set -u
R=/root/sp_rootfs
D="/mnt/h/Ai projects/SonicPad/artifacts/rootfs-subset"
mkdir -p "$D/usr/bin" "$D/usr/lib/python3.7" "$D/usr/share"
cp -a $R/usr/bin/python3.7 "$D/usr/bin/" 2>/dev/null
cp -a $R/usr/lib/python3.7 "$D/usr/lib/" 2>/dev/null
cp -a $R/usr/share/creality-env "$D/usr/share/" 2>/dev/null
mkdir -p "$D/usr/share/klipper-brain"
cp -a $R/usr/share/klipper-brain/CrealityPrint "$D/usr/share/klipper-brain/" 2>/dev/null
du -sh "$D"
echo "<h3>done</h3>"