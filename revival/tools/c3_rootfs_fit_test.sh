#!/bin/bash
# Explicit offline firmware-fit experiment for the compressed runtime.
# Builds two squashfs images from the extracted official 54.20 rootfs using
# gzip/256K blocks (same compression/block size as the vendor rootfs):
#   base     - untouched clone
#   replace  - vendor Klipper/Moonraker components removed, C3 runtime archive added
# Compare both against the real 512 MiB rootfsA/rootfsB partition.
set -e
SRC=/root/sp_rootfs
BUNDLE=${C3_BUNDLE:-/root/c2/c3-runtime-bundle.tar.gz}
WORK=/root/c3-fit
ORIG=/mnt/h/Ai\ projects/SonicPad/artifacts/firmware/extract-1.0.6.54.20/swu/rootfs
OUTDIR="/mnt/h/Ai projects/SonicPad/artifacts/phase0c3"
PART_BYTES=$((524288 * 1024))  # /proc/partitions: mmcblk0p7/p8 = 524288 KiB
mkdir -p "$WORK"
OUT="$OUTDIR/rootfs-fit"
mkdir -p "$OUT"
rm -rf "$WORK/base" "$WORK/replace" "$OUT"/*.sqsh 2>/dev/null || true

echo "== inputs =="
ls -lh "$ORIG" "$BUNDLE"
sha256sum "$BUNDLE" | tee "$OUT/runtime-bundle.sha256.txt"
cp "$BUNDLE" "$OUTDIR/runtime-bundle-c3.tar.gz"
python3 - <<'PY'
from pathlib import Path
p=Path('/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/vendor-kernel-4.9.191.bin')
# Just record partition constant/reference; actual values are documented separately.
print("partition_bytes", 524288*1024)
PY

echo "== baseline hardlink clone + squashfs =="
cp -al "$SRC" "$WORK/base"
mksquashfs "$WORK/base" "$OUT/base.sqsh" -comp gzip -b 262144 -noappend -no-progress -quiet
ls -l "$OUT/base.sqsh"

echo "== replacement clone =="
cp -al "$SRC" "$WORK/replace"
rm -rf "$WORK/replace/usr/share/klipper" \
       "$WORK/replace/usr/share/klippy-env" \
       "$WORK/replace/usr/share/moonraker" \
       "$WORK/replace/usr/share/moonraker-env"
mkdir -p "$WORK/replace/usr/share/sonicpad-runtime"
cp "$BUNDLE" "$WORK/replace/usr/share/sonicpad-runtime/runtime.tar.gz"
mksquashfs "$WORK/replace" "$OUT/replace.sqsh" -comp gzip -b 262144 -noappend -no-progress -quiet
ls -l "$OUT/replace.sqsh"

python3 - <<'PY'
import json, os
from pathlib import Path
out=Path('/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/rootfs-fit')
part=524288*1024
b=json.load(open(out/'fit-results.json')) if (out/'fit-results.json').exists() else {}
base=(out/'base.sqsh').stat().st_size
rep=(out/'replace.sqsh').stat().st_size
b.update({
    'partition_limit_bytes': part,
    'partition_limit_mib': round(part/1048576,2),
    'baseline_squashfs_bytes': base,
    'baseline_squashfs_mib': round(base/1048576,2),
    'replacement_squashfs_bytes': rep,
    'replacement_squashfs_mib': round(rep/1048576,2),
    'baseline_headroom_bytes': part-base,
    'replacement_headroom_bytes': part-rep,
    'baseline_fits': base <= part,
    'replacement_fits': rep <= part,
    'files_removed': ['/usr/share/klipper','/usr/share/klippy-env','/usr/share/moonraker','/usr/share/moonraker-env'],
    'runtime_archive': str(Path('/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/runtime-bundle-c3.tar.gz')),
})
with open(out/'fit-results.json','w') as f: json.dump(b,f,indent=2)
print(json.dumps(b,indent=2))
PY
# The base/replace hardlink clones are scratch; keep the squashfs sizes/results.
rm -rf "$WORK/base" "$WORK/replace"
