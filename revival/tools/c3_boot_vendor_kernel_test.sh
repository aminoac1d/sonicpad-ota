#!/bin/bash
set +e
K="/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/vendor-kernel-4.9.191.bin"
I=/root/c2/initramfs49-min.cpio.gz
rm -f /root/c2/qemu49-vendor.log
timeout 45 qemu-system-aarch64 -M virt -cpu cortex-a53 -m 1024 -display none -monitor none -serial file:/root/c2/qemu49-vendor.log -no-reboot -kernel "$K" -initrd "$I" -append "console=ttyS0 earlyprintk=sunxi-uart,0x05000000 rdinit=/init" > /root/c2/qemu49-vendor.stdout 2>&1
rc=$?
echo "qemu_rc=$rc"
echo "log_bytes=$(wc -c < /root/c2/qemu49-vendor.log 2>/dev/null)"
cat /root/c2/qemu49-vendor.log 2>/dev/null | head -20