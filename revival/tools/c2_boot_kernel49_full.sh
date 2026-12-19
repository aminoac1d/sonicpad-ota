#!/bin/bash
set +e
rm -f /root/c2/qemu49-full.log
timeout 600 qemu-system-aarch64 -M virt -cpu cortex-a53 -smp 2 -m 2048 -display none -monitor none -serial file:/root/c2/qemu49-full.log -no-reboot -kernel /root/c2/kernel49/boot/vmlinuz-4.9.0-13-arm64 -initrd /root/c2/initramfs49-full.cpio.gz -append "console=ttyAMA0 earlycon=pl011,0x09000000 rdinit=/init" > /root/c2/qemu49-full.stdout 2>&1
echo "qemu_rc=$?"
echo "== log key =="; grep -nE "FULL49_|INITRAMFS|Kernel panic|Traceback|ERROR|error|not found|klipper_socket|moonraker_info|WS_RESULT|KLIPPER_LOG|MOONRAKER_LOG|FULL49_TEST_DONE|Python 3|ssl |sqlite" /root/c2/qemu49-full.log | head -80
echo "== log tail =="; tail -80 /root/c2/qemu49-full.log


