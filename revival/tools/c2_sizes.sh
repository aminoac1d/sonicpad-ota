#!/bin/bash
P="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto"
echo "== component sizes =="
du -sh /root/c2/python "$P/site/klipper" "$P/site/moonraker" /root/c2/src/klipper-0.14.0/klippy /root/c2/src/moonraker-0.11.0/moonraker /root/c2/initramfs49-full 2>/dev/null
echo "== compressed archives =="; ls -lh "/mnt/h/Ai projects/SonicPad/sources/upstream/c2/cpython-3.12.16-aarch64-unknown-linux-gnu-install_only.tar.gz" /root/c2/initramfs49-full.cpio.gz
echo "== key lib sizes =="; ls -lh /root/sp_rootfs/usr/lib/libsodium.so.18 /root/sp_rootfs/lib/libstdc++.so.6 /root/sp_rootfs/usr/lib/libz.so.1 /root/c2/src/klipper-0.14.0/klippy/chelper/c_helper.so /root/c2/src/klipper-0.14.0/out/klipper.dict