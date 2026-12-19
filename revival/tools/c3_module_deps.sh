#!/bin/bash
M=/root/c2/kernel49/lib/modules/4.9.0-13-arm64
for f in "$M/kernel/drivers/char/hw_random/rng-core.ko" "$M/kernel/drivers/char/hw_random/virtio-rng.ko" "$M/kernel/drivers/virtio/virtio.ko" "$M/kernel/drivers/virtio/virtio_ring.ko" "$M/kernel/drivers/virtio/virtio_pci.ko"; do
  [ -f "$f" ] || continue
  modinfo -F filename "$f" 2>/dev/null | head -1
  modinfo -F depends "$f" 2>/dev/null | head -1
done
ls -l /root/c2/kernel49/lib/modules/4.9.0-13-arm64/kernel/drivers/char/hw_random/