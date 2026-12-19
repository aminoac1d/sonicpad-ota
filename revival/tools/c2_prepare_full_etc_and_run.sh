#!/bin/bash
set -e
# Free host CPU for the full-system 4.9 run.
for f in /root/c2/klippy.pid /root/c2/moonraker.pid; do [ -f "$f" ] && kill $(cat "$f") 2>/dev/null || true; done
pkill -f "klippy/klippy.py" 2>/dev/null || true
pkill -f "moonraker/moonraker.py" 2>/dev/null || true
pgrep -af "qemu-system-aarch64" || true
pkill -f "qemu-system-aarch64 -M virt.*vmlinuz-4.9.0-13-arm64" 2>/dev/null || true
I=/root/c2/initramfs49-full
mkdir -p "$I/etc"
cat > "$I/etc/hosts" <<'EOF'
127.0.0.1 localhost localhost.localdomain sonicpad-c2
::1 localhost ip6-localhost ip6-loopback
EOF
echo "sonicpad-c2" > "$I/etc/hostname"
cat > "$I/etc/nsswitch.conf" <<'EOF'
passwd: files
group: files
hosts: files dns
EOF
cat > "$I/etc/resolv.conf" <<'EOF'
nameserver 127.0.0.1
EOF
cat > "$I/etc/passwd" <<'EOF'
root:x:0:0:root:/root:/bin/sh
EOF
cat > "$I/etc/group" <<'EOF'
root:x:0:
EOF
# Add hostname applet and adjust init wait to 180s, printing stdout diagnostics.
ln -sf busybox "$I/bin/hostname"
sed -i 's/^sleep 90$/sleep 180/' "$I/init"
# insert stdout diagnostics before KLIPPER_LOG_TAIL
if ! grep -q "MOONRAKER_STDOUT_TAIL" "$I/init"; then
  sed -i '/^echo "KLIPPER_LOG_TAIL:"/i echo "MOONRAKER_STDOUT_TAIL:" > /dev/console\ntail -20 /tmp/moonraker.stdout > /dev/console 2>&1' "$I/init"
fi
cd "$I"
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full.cpio.gz
ls -lh /root/c2/initramfs49-full.cpio.gz