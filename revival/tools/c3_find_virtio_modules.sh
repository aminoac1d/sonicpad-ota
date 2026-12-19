#!/bin/bash
find /root/c2/kernel49/lib/modules -type f \( -name "virtio*.ko" -o -name "hw_random*.ko" -o -name "virtio_rng.ko" \) | sort | head -20