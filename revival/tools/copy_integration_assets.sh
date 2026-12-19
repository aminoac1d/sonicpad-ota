set -u
SRC=/root/sp_rootfs
DST="/mnt/h/Ai projects/SonicPad/artifacts/rootfs-subset"
for d in usr/share/klipper-brain usr/share/script usr/share/klipper usr/share/moonraker usr/share/fluidd usr/share/mainsail usr/share/localslicer etc; do
  if [ -d "$SRC/$d" ]; then
    mkdir -p "$(dirname "$DST/$d")"
    cp -a "$SRC/$d" "$(dirname "$DST/$d")/" 2>/dev/null
    echo "copied $d"
  else
    echo "absent $d"
  fi
done
du -sh "$DST"