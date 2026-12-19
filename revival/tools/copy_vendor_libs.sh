set -u
SRC=/root/sp_rootfs
DST="/mnt/h/Ai projects/SonicPad/artifacts/rootfs-subset"
cp -a "$SRC/usr/lib/." "$DST/usr/lib/" 2>/dev/null
echo "lib copied"
du -sh "$DST/usr/lib"