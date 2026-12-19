#!/bin/bash
# Copy the vendor static frontends into the Windows-side subset (explicit paths).
set -u
SRC=/root/sp_rootfs/usr/share
DST="/mnt/h/Ai projects/SonicPad/artifacts/rootfs-subset/usr/share"
mkdir -p "$DST"
cp -a "$SRC/fluidd-pad" "$DST/"
cp -a "$SRC/fluidd" "$DST/"
cp -a "$SRC/qtResource" "$DST/"
# remove the stray copies made when the destination variable was empty
rm -rf /fluidd-pad /fluidd
du -sh "$DST/fluidd-pad" "$DST/fluidd" "$DST/qtResource"
ls "$DST/fluidd-pad/index.html"
