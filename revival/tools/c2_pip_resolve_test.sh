#!/bin/bash
set +e
mkdir -p /root/c2/wheels-test
echo "== Klipper v0.14.0 pip download (cp312/aarch64 manylinux2014) =="
timeout 600 python3 -m pip download --disable-pip-version-check --dest /root/c2/wheels-test/klipper \
  --only-binary=:all: --python-version 3.12 --implementation cp --abi cp312 \
  --platform manylinux2014_aarch64 --platform manylinux_2_17_aarch64 --platform linux_aarch64 \
  -r /root/c2/src/klipper-0.14.0/scripts/klippy-requirements.txt 2>&1 | tail -30
echo "rc=${PIPESTATUS[0]}"
echo "== Moonraker v0.11.0 pip download =="
cd /root/c2/src/moonraker-0.11.0/scripts
timeout 600 python3 -m pip download --disable-pip-version-check --dest /root/c2/wheels-test/moonraker \
  --only-binary=:all: --python-version 3.12 --implementation cp --abi cp312 \
  --platform manylinux2014_aarch64 --platform manylinux_2_17_aarch64 --platform linux_aarch64 \
  -r moonraker-requirements.txt 2>&1 | tail -30
echo "rc=${PIPESTATUS[0]}"
ls /root/c2/wheels-test/klipper /root/c2/wheels-test/moonraker 2>/dev/null | head -50