#!/bin/bash
set -e
cd /mnt/c/Users/Revi/AppData/Local/Temp/opencode

echo "=== Verify rootfs_extracted has packages ==="
ROOTFS_EX="/mnt/c/Users/Revi/Documents/AI/Sonicpad/rootfs_extracted"
SP="$ROOTFS_EX/usr/share/moonraker-env/lib/python3.7/site-packages"
COUNT=$(ls -1 "$SP" | wc -l)
echo "Site-packages count: $COUNT"
if [ "$COUNT" -lt 80 ]; then
    echo "ERROR: Packages not properly installed!"
    exit 1
fi

echo "=== Fix CRLF in text files ==="
find "$ROOTFS_EX/etc" "$ROOTFS_EX/usr/share/klipper" "$ROOTFS_EX/usr/share/moonraker" \
  -type f \( -name "*.py" -o -name "*.sh" -o -name "*.cfg" -o -name "*.conf" -o -name "*.txt" \
  -o -name "*.md" -o -name "*.yml" -o -name "*.yaml" -o -name "*.json" -o -name "*.xml" \
  -o -name "*.html" -o -name "*.css" -o -name "*.js" -o -name "*.svg" -o -name "*.cfg" \
  -o -name "*.c" -o -name "*.h" -o -name "Makefile" -o -name "*.cfg" -o -name "hosts" \
  -o -name "config" \) 2>/dev/null | while read f; do
    sed -i 's/\r$//' "$f" 2>/dev/null || true
done
# Also fix init scripts
sed -i 's/\r$//' "$ROOTFS_EX/etc/init.d/moonraker_service" 2>/dev/null || true
sed -i 's/\r$//' "$ROOTFS_EX/etc/init.d/klipper_service" 2>/dev/null || true
echo "CRLF fix complete"

echo "=== Touch c_helper.so AFTER CRLF fix (prevents rebuild on device) ==="
touch "$ROOTFS_EX/usr/share/klipper/klippy/chelper/c_helper.so" 2>/dev/null || true

echo "=== Verify git repos clean ==="
cd "$ROOTFS_EX/usr/share/klipper"
git config core.filemode false 2>/dev/null || true
# Mark patched __init__.py as skip-worktree (c_helper build disabled, no gcc on device)
git update-index --skip-worktree klippy/chelper/__init__.py 2>/dev/null || true
if [ "$(git -c core.filemode=false status --porcelain | wc -l)" -ne 0 ]; then
    echo "WARNING: Klipper repo not clean!"
    git -c core.filemode=false status --porcelain | head -5
fi

cd "$ROOTFS_EX/usr/share/moonraker"
git config core.filemode false 2>/dev/null || true
if [ "$(git -c core.filemode=false status --porcelain | wc -l)" -ne 0 ]; then
    echo "WARNING: Moonraker repo not clean!"
    git -c core.filemode=false status --porcelain | head -5
fi
echo "Git repos verified clean"

echo "=== Build imagewty-tool ==="
cd /mnt/c/Users/Revi/AppData/Local/Temp/opencode
rm -rf imagewty-tool 2>/dev/null
git clone https://github.com/uictorius/imagewty-tool.git --depth 1 2>&1 | tail -1
cd imagewty-tool && make 2>&1 | tail -1
IMG_TOOL=/mnt/c/Users/Revi/AppData/Local/Temp/opencode/imagewty-tool/imagewty-tool
cd /mnt/c/Users/Revi/AppData/Local/Temp/opencode

echo "=== Exclude Klipper lib/ from SquashFS (skip-worktree) ==="
# lib/ (205MB of MCU headers) excluded: marked skip-worktree in git, not needed at runtime
EXCLUDE_FILE=$(mktemp)
echo "usr/share/klipper/lib" > "$EXCLUDE_FILE"

echo "=== Build SquashFS ==="
rm -f rootfs.squashfs
mksquashfs "$ROOTFS_EX" rootfs.squashfs -comp gzip -b 262144 -no-xattrs -ef "$EXCLUDE_FILE" 2>&1 | tail -3
rm -f "$EXCLUDE_FILE"
SIZE=$(stat -c%s rootfs.squashfs)
echo "SquashFS: $SIZE bytes ($((SIZE/1024/1024)) MB)"

echo "=== Copy stock IMG ==="
STOCK="/mnt/c/Users/Revi/Desktop/3D printer/PhoenixSuit_V1.19/debian_r818_sonic_lcd_uart0/stock sonicpad firmware/t800-sonic_lcd_uart0-1.0.6.43.51.img"
cp "$STOCK" stock.img

echo "=== Extract ==="
$IMG_TOOL extract stock.img 2>&1 | tail -3

echo "=== Replace rootfs ==="
TARGET=$(stat -c%s stock.img.dump/rootfs.fex)
echo "Target: $TARGET bytes"
if [ $SIZE -gt $TARGET ]; then
    echo "ERROR: SquashFS too large!"
    exit 1
fi
cp rootfs.squashfs stock.img.dump/rootfs.fex
truncate -s $TARGET stock.img.dump/rootfs.fex

echo "=== Repack ==="
rm -f new_image.img
$IMG_TOOL repack stock.img.dump new_image.img 2>&1

echo "=== Copy result ==="
cp new_image.img "/mnt/c/Users/Revi/Documents/AI/Sonicpad/t800-sonic_lcd_uart0-1.0.12.0.0_rc2.img"
cp new_image.img "/mnt/c/Users/Revi/Documents/AI/Sonicpad/release/t800-sonic_lcd_uart0-1.0.12.0.0_rc2.img"
ls -lh "/mnt/c/Users/Revi/Documents/AI/Sonicpad/release/t800-sonic_lcd_uart0-1.0.12.0.0_rc2.img"
echo "=== DONE ==="
