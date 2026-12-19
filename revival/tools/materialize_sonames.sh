set -u
SRC=/root/sp_rootfs/usr/lib
DST="/mnt/h/Ai projects/SonicPad/artifacts/rootfs-subset/usr/lib"
n=0
while IFS= read -r link; do
  name=$(basename "$link")
  if [ ! -e "$DST/$name" ]; then
    cp -L "$link" "$DST/$name" 2>/dev/null && n=$((n+1))
  fi
done < <(find "$SRC" -maxdepth 1 -type l)
echo "materialized $n symlink names"