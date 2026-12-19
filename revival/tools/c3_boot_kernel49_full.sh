#!/bin/bash
set +e
rm -f /root/c2/qemu49-full-c3.log
timeout 2400 qemu-system-aarch64 -M virt -cpu cortex-a53 -smp 2 -m 2048 \
  -display none -monitor none -serial file:/root/c2/qemu49-full-c3.log -no-reboot \
  -kernel /root/c2/kernel49/boot/vmlinuz-4.9.0-13-arm64 \
  -initrd /root/c2/initramfs49-full-c3.cpio.gz \
  -device virtio-rng-pci -append "console=ttyAMA0 earlycon=pl011,0x09000000 rdinit=/init" \
  > /root/c2/qemu49-full-c3.stdout 2>&1
echo "qemu_rc=$?"
echo "== key lines =="
grep -nE "C3_|READY_AT|TIMEOUT|WAITING|Traceback|Error|ENOSYS|Printer is ready|Klippy" /root/c2/qemu49-full-c3.log | tail -80
echo "== tail =="
tail -60 /root/c2/qemu49-full-c3.log