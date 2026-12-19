#!/bin/bash
set +e
# Use ext4 paths for speed; the initramfs runtime tree contains the Klipper site and setuptools/pkg_resources.
SITE=/root/c2/initramfs49-full/opt/sonicpad-runtime/site/klipper
CAN=/root/c2/can-site
export PYTHONPATH="$SITE:$CAN"
echo "== setuptools/pkg_resources version =="
timeout 30 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B -c "import pkg_resources; print(pkg_resources.__file__)" 2>&1 | tail -3
echo "== import can with setuptools + pkg_resources (ext4) =="
timeout 180 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B -c "import can; print('can', can.__version__)" 2>&1 | tail -5
echo "can import rc=$?"