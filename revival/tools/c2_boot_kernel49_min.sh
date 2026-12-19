#!/bin/bash
set -e
I=/root/c2/initramfs49-min
rm -rf "$I"
mkdir -p "$I/bin" "$I/sbin" "$I/lib" "$I/proc" "$I/sys" "$I/dev" "$I/tmp"
cp -L /root/sp_rootfs/bin/busybox "$I/bin/busybox"
for app in sh mount umount uname cat ls echo poweroff reboot sleep dmesg; do ln -s busybox "$I/bin/$app"; done
ln -sf ../bin/busybox "$I/sbin/poweroff"; ln -sf ../bin/busybox "$I/sbin/reboot"
for lib in libc.so.6 libm.so.6 libpthread.so.0 libdl.so.2 librt.so.1 libutil.so.1 libgcc_s.so.1 libcrypt.so.1 libresolv.so.2 libnss_files.so.2; do
  if [ -e "/root/sp_rootfs/lib/$lib" ]; then cp -L "/root/sp_rootfs/lib/$lib" "$I/lib/$lib"; fi
done
cp -L /root/sp_rootfs/lib/ld-linux-aarch64.so.1 "$I/lib/ld-linux-aarch64.so.1"
cat > "$I/init" <<'EOF'
#!/bin/sh
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
echo "INITRAMFS49_BOOT_OK" > /dev/console
uname -a > /dev/console
cat /proc/version > /dev/console
/opt/python/bin/python3.12 -V > /dev/console 2>&1 || true
echo "INITRAMFS49_TEST_DONE" > /dev/console
poweroff -f
EOF
chmod +x "$I/init"
# python minimal for later: include standalone Python in this test? keep minimal first
cd "$I"
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -9 > /root/c2/initramfs49-min.cpio.gz
ls -lh /root/c2/initramfs49-min.cpio.gz
echo "== qemu boot minimal 4.9 kernel =="
timeout 120 qemu-system-aarch64 -M virt -cpu cortex-a53 -m 1024 -nographic -kernel /root/c2/kernel49/boot/vmlinuz-4.9.0-13-arm64 -initrd /root/c2/initramfs49-min.cpio.gz -append "console=ttyAMA0 earlycon=pl011,0x09000000 rdinit=/init" -no-reboot > /root/c2/qemu49-min.log 2>&1
echo "qemu_rc=$?"
tail -40 /root/c2/qemu49-min.log