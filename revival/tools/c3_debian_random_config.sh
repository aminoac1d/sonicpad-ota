#!/bin/bash
set +e
echo "== 4.9.228 config random/virtio =="; grep -E "CONFIG_(HW_RANDOM|HW_RANDOM_VIRTIO|VIRTIO|VIRTIO_PCI|VIRTIO_MMIO|VIRTIO_RING|DEVTMPFS|SERIAL_AMBA_PL011)" /root/c2/kernel49/boot/config-4.9.0-13-arm64 | head -30
echo "== virtio rng module =="; find /root/c2/kernel49/lib/modules -iname "*rng*" -o -iname "virtio*.ko" | head -20