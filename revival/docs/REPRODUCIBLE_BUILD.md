# SonicPad Revival — Phase 0C-2 Reproducible Build and Test Guide

**Date:** 2026-12-19  
**Purpose:** Recreate the Candidate A offline runtime prototype and its tests without using a compiler or package manager on the SonicPad.  
**Companion reports:** [PHASE0C2_RUNTIME_REPORT.md](PHASE0C2_RUNTIME_REPORT.md), [RUNTIME_COMPATIBILITY_MATRIX.md](RUNTIME_COMPATIBILITY_MATRIX.md), [RESOURCE_BUDGET.md](RESOURCE_BUDGET.md).

> The physical device was only probed read-only. No build or test step below was run on the device.

## 1. Pinned inputs

| Input | Pinned version | SHA256 / commit | Local path |
|---|---|---|---|
| CPython standalone | 3.12.16, python-build-standalone 20261215, `aarch64-unknown-linux-gnu-install_only` | `71bdb4f0109369e12e46517eaf12b0b665164afa7742845e7bca9344ae66e7ae` | [sources/upstream/c2](../sources/upstream/c2) |
| Klipper | v0.14.0 | tag commit `c9559fa04ec6b11fb1a9a1610903546319fcf310`; tarball SHA256 `ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03` | same |
| Moonraker | v0.11.0 | commit `985c1d0bbeb90bc057d34a232c9dc3b05e0c6c8d`; tarball SHA256 `bba9042e9fc904b30cd46690320fec2bffe27c4458b539db65560582c6318ab3` | same |
| Debian arm64 test kernel | 4.9.0-13-arm64, package 4.9.228-1 | `.deb` SHA256 `100871e08955bc1d4f7d15faaa2a23c4a7345fb30ca2ed84434cebef87ba538f` | WSL `/root/c2/dl/linux-image-4.9.0-13-arm64_4.9.228-1_arm64.deb` |
| manylinux builder | `quay.io/pypa/manylinux2014_aarch64:latest` | image digest recorded by Docker pull | Docker Desktop |

Upstream retrieval URLs:
- CPython: `https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-aarch64-unknown-linux-gnu-install_only.tar.gz`
- Klipper: `https://github.com/Klipper3d/klipper/archive/refs/tags/v0.14.0.tar.gz`
- Moonraker: `https://github.com/Arksine/moonraker/archive/refs/tags/v0.11.0.tar.gz`

Current-master references (not used in the prototype): Klipper `9ef7a5b018ce7e5c35ea1a5f25ffe332d9bf9247` (2026-12-11), Moonraker `73e8d797660c157ba5740820bef4238c5537e731` (2026-12-02). See [upstream-metadata.txt](../artifacts/phase0c2/upstream-metadata.txt).

Input archive hashes are also saved in [SHA256SUMS-inputs.txt](../artifacts/phase0c2/SHA256SUMS-inputs.txt).

## 2. Host tools used

- Windows PowerShell + WSL2 Ubuntu (for qemu-user and qemu-system).
- `qemu-aarch64` and `qemu-system-aarch64` 10.2.1.
- Docker Desktop with arm64 emulation; manylinux2014 aarch64 image for wheels and c_helper.
- Extracted official 54.20 rootfs at WSL `/root/sp_rootfs` (`artifacts/rootfs-subset` is a subset) with glibc 2.23. The official 54.20 rootfs was only used offline.

The shell helpers live in [tools/](../tools). They assume these WSL paths:
- `/root/c2/python` — extracted CPython 3.12.16.
- `/root/c2/src/klipper-0.14.0`, `/root/c2/src/moonraker-0.11.0` — extracted pinned sources.
- `/root/c2/src/klipper-0.14.0/out/klipper.dict` — linuxprocess dictionary.
- `/root/sp_rootfs` — extracted device rootfs.
- Workspace artifacts: `artifacts/phase0c2/proto` (wheels, site packages, reports), `artifacts/phase0c2/out`, `tests/portable-shell` (Phase 0B integration scripts).

## 3. Build steps

### 3.1 Extract inputs

```bash
# Python standalone (top-level directory is python/)
tar -xzf cpython-3.12.16-aarch64-unknown-linux-gnu-install_only.tar.gz -C /root/c2/
# Klipper and Moonraker tarballs are extracted under /root/c2/src/
# Verify before extraction:
sha256sum cpython-3.12.16-aarch64-unknown-linux-gnu-install_only.tar.gz \
  klipper-v0.14.0.tar.gz moonraker-v0.11.0.tar.gz
```

Expected values are in [SHA256SUMS-inputs.txt](../artifacts/phase0c2/SHA256SUMS-inputs.txt).

### 3.2 Build missing cp312 aarch64 wheels

The prototype's `pip download` could not find manylinux2014 cp312 wheels for greenlet 3.3.2 and MarkupSafe 1.1.1, and streaming-form-data 2.1.0 needed a source build. These were built inside the manylinux2014 aarch64 container. Exact versions are recorded in [proto/reports](../artifacts/phase0c2/proto/reports) and [proto/wheels](../artifacts/phase0c2/proto/wheels).

Representative command inside the container:

```bash
/opt/python/cp312-cp312/bin/pip wheel --no-deps --wheel-dir /work/wheels \
  greenlet==3.3.2 MarkupSafe==1.1.1 streaming-form-data==2.1.0 \
  preprocess-cancellation==0.2.1 libnacl==2.1.0
```

The actual build log is [proto/build-wheels.log](../artifacts/phase0c2/proto/build-wheels.log). This produced:
- `greenlet-3.3.2-cp312-cp312-linux_aarch64.whl`
- `markupsafe-1.1.1-cp312-cp312-linux_aarch64.whl`
- `streaming_form_data-2.1.0-cp312-cp312-linux_aarch64.whl`
- `preprocess_cancellation-0.2.1-py3-none-any.whl`
- `libnacl-2.1.0-py3-none-any.whl`

### 3.3 Install private site packages

Klipper requirement file: [proto/klipper-requirements-c2-no-can.txt](../artifacts/phase0c2/proto/klipper-requirements-c2-no-can.txt). It is Klipper v0.14.0 requirements with the `python-can==3.3.4` line removed because that version is unavailable on PyPI; CAN is therefore untested. Moonraker uses [proto/moonraker-requirements-c2.txt](../artifacts/phase0c2/proto/moonraker-requirements-c2.txt).

Representative install commands (run in the manylinux env with cp312; a Windows-volume path is `/work`):

```bash
/opt/python/cp312-cp312/bin/pip install --target /work/site/klipper \
  --find-links /work/wheels -r /work/klipper-requirements-c2-no-can.txt
/opt/python/cp312-cp312/bin/pip install --target /work/site/moonraker \
  --find-links /work/wheels -r /work/moonraker-requirements-c2.txt
```

Exact resolutions and installed versions:
- [proto/reports/klipper-install-report.json](../artifacts/phase0c2/proto/reports/klipper-install-report.json)
- [proto/reports/moonraker-install-report.json](../artifacts/phase0c2/proto/reports/moonraker-install-report.json)
- [proto/reports/klipper-lock.txt](../artifacts/phase0c2/proto/reports/klipper-lock.txt)
- [proto/reports/moonraker-lock.txt](../artifacts/phase0c2/proto/reports/moonraker-lock.txt)

Selected versions:
- Klipper: cffi 2.1.1, greenlet 3.3.2, Jinja2 2.11.3, MarkupSafe 1.1.1, msgspec 0.19.0, pyserial 3.4, setuptools 78.1.1, pycparser 3.12 (plus no python-can).
- Moonraker: tornado 6.5.8, pyserial 3.4, Pillow 12.2.0, streaming-form-data 2.1.0, distro 1.9.0, inotify-simple 2.0.1, libnacl 2.1.0, paho-mqtt 2.1.0, zeroconf 0.150.0, preprocess-cancellation 0.2.1, Jinja2 3.1.6, MarkupSafe 3.0.4, dbus-fast 5.0.22, apprise 1.13.0, ldap3 2.9.1, python-periphery 2.4.1, importlib_metadata 9.0.0 and transitive dependencies listed in the lock file.

### 3.4 Build Klipper c_helper offline

Klipper's `c_helper.so` was built in the manylinux2014 aarch64 container using the Klipper source and a compiler, then copied into the runtime. The build log is [proto/build-chelper.log](../artifacts/phase0c2/proto/build-chelper.log):

- 417,792 bytes
- only `NEEDED libc.so.6`
- only `GLIBC_2.17` version references

A representative build trigger is importing Klipper's chelper with the desired source tree and dependencies available, e.g. running Klippy in the container until `chelper` is loaded. Confirm the result with:

```bash
readelf -d klippy/chelper/c_helper.so | grep NEEDED   # libc.so.6 only
readelf --version-info klippy/chelper/c_helper.so | grep -o 'GLIBC_[0-9.]*' | sort -u
```

The copied `c_helper.so` must keep a timestamp newer than its sources in the runtime tree; otherwise Klipper tries to rebuild it. The runtime container and initramfs have no compiler and started Klipper without rebuilding.

### 3.5 Build the matching Klipper dictionary

For simulated, hardware-free operation:

```bash
cd /root/c2/src/klipper-0.14.0
cp test/configs/linuxprocess.config .config
make olddefconfig
make -j2
# output: out/klipper.dict (~13 KB)
```

Helper: [tools/c2_build_linuxprocess_dict.sh](../tools/c2_build_linuxprocess_dict.sh). The dictionary was used with `test/klippy/linuxtest.cfg` and with a custom Linux-process printer config. The original hostsimulator dictionary lacked `ADC_MAX`; the linuxprocess dictionary is required for heater/sensor configurations.

### 3.6 Assemble the runtime tree

The runtime tree used for size measurements and the initramfs is:

```text
sonicpad-runtime/
  python/                  # extracted CPython 3.12.16
  site/klipper/            # private Klipper dependencies
  site/moonraker/          # private Moonraker dependencies
  klipper/klippy/          # Klipper source including c_helper.so
  klipper/klippy/chelper/c_helper.so
  moonraker/moonraker/     # Moonraker package
  config/                  # modern runtime-only config
  dict/klipper.dict        # in initramfs; runtime config references it
  tools/
  lib/                     # optional private libraries
```

The clean tar.gz is [artifacts/phase0c2/runtime-bundle.tar.gz](../artifacts/phase0c2/runtime-bundle.tar.gz) (71 MiB; SHA256 `c6bd65dc780b03af886e41bc504b5ccf70d18ea4873cbb547adfc8fb3ca494c4`).

Representative runtime start commands (from the Docker image entrypoint; see [proto/start.sh](../artifacts/phase0c2/proto/start.sh)):

```bash
R=/opt/sonicpad-runtime   # or /mnt/UDISK/sonicpad-runtime/current on the device
cd "$R/klipper"
PYTHONPATH="$R/site/klipper" "$R/python/bin/python3.12" \
  klippy/klippy.py "$R/config/printer-sim-full.cfg" \
  -o /tmp/klipper.out -d "$R/dict/klipper.dict" \
  -a /tmp/klippy_uds -I /tmp/klippy_input -l /tmp/klipper.log &
PYTHONPATH="$R/site/moonraker:$R/moonraker" "$R/python/bin/python3.12" \
  "$R/moonraker/moonraker/moonraker.py" \
  -d /tmp/moonraker-data -c "$R/config/moonraker.cfg" -l /tmp/moonraker.log &
```

The runtime has no compiler; no package installation is performed at startup.

## 4. Test procedures

### 4.1 qemu-user tests with the extracted 54.20 rootfs/glibc

Run aarch64 binaries with `qemu-aarch64 -L /root/sp_rootfs`. Examples:

```bash
# Klipper import test
cd /root/c2/src/klipper-0.14.0
PYTHONPATH="<site/klipper>" \
  qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 \
  klippy/klippy.py --import-test
```

The actual paths used from WSL were:
- Klipper source: `/root/c2/src/klipper-0.14.0`
- Moonraker source: `/root/c2/src/moonraker-0.11.0`
- Site packages: `/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/...`

Klipper batch simulation:

```bash
printf 'G4 P1000\n' > /root/c2/test-linux.gcode
cd /root/c2/src/klipper-0.14.0
PYTHONPATH="<site/klipper>" qemu-aarch64 -L /root/sp_rootfs \
  /root/c2/python/bin/python3.12 klippy/klippy.py test/klippy/linuxtest.cfg \
  -i /root/c2/test-linux.gcode -o /root/c2/klipper-linux.out \
  -d /root/c2/src/klipper-0.14.0/out/klipper.dict \
  -l /root/c2/klipper-linux.log -v
```

Result recorded in [qemu-logs/klipper-linux.log](../artifacts/phase0c2/qemu-logs/klipper-linux.log): `Configured MCU 'mcu' (500 moves)`, exit 0.

Live Klipper + Moonraker were started with API UDS `/tmp/klippy_uds` and Moonraker HTTP on `127.0.0.1:7125`; see [moonraker-http-probe.txt](../artifacts/phase0c2/moonraker-http-probe.txt). `LD_LIBRARY_PATH` was set to a test alias of the device libsodium for the qemu-user host; the environment-specific alias is **not** a target requirement (the device loader can load its own `libsodium.so.18`).

### 4.2 WebSocket stability probe

`tools/c2_ws_probe.py` is dependency-free Python (run with a normal host Python, not necessarily the target runtime). It performs the WebSocket handshake with a one-shot token, sends JSON-RPC requests every 250 ms and records responses/notifications.

```bash
python3 "H:/Ai projects/SonicPad/tools/c2_ws_probe.py" 60 \
  "H:/Ai projects/SonicPad/artifacts/phase0c2/ws-probe-60s.json"
```

The run used the live Moonraker at `127.0.0.1:7125`; results are in [ws-probe-60s.json](../artifacts/phase0c2/ws-probe-60s.json) and [ws-probe-60s.stdout.txt](../artifacts/phase0c2/ws-probe-60s.stdout.txt).

### 4.3 Docker frontend/Django integration

The prototype image is built from [proto/Dockerfile.runtime](../artifacts/phase0c2/proto/Dockerfile.runtime):

```powershell
cd "H:\Ai projects\SonicPad\artifacts\phase0c2\proto"
docker build --platform linux/arm64 -f Dockerfile.runtime -t sp-runtime:latest .
docker network create sp-net
docker run -d --name sp-runtime --network sp-net --platform linux/arm64 sp-runtime:latest
```

Phase 0B images `sp-backend` and `sp-ui` were reused. The new UI entrypoint [tests/portable-shell/ui_runtime_entry.sh](../tests/portable-shell/ui_runtime_entry.sh) starts:
- nginx on 8000 for the vendor `fluidd-pad` bundle and Django proxy,
- the CORS preflight proxy [nginx-moonraker-cors.conf](../tests/portable-shell/nginx-moonraker-cors.conf) on 7125,
- Xvfb and the vendor QML shell.

Representative launch commands (paths in the workspace are `H:/Ai projects/SonicPad/...`):

```powershell
docker run -d --name sp-backend --network sp-net --platform linux/arm64 `
  -v "H:/Ai projects/SonicPad/artifacts/rootfs-subset:/sp:ro" `
  -v "H:/Ai projects/SonicPad/artifacts/phase0c2/fake_udisk-backend:/mnt/UDISK" `
  -v "H:/Ai projects/SonicPad/tests/portable-shell:/tests:ro" `
  -v "H:/Ai projects/SonicPad/artifacts/phase0c2/out:/out" `
  sp-backend:latest bash /tests/backend_entry.sh

docker run -d --name sp-ui --network sp-net --platform linux/amd64 `
  -v "H:/Ai projects/SonicPad/artifacts/rootfs-subset:/sp:ro" `
  -v "H:/Ai projects/SonicPad/artifacts/phase0c2/fake_udisk-ui:/mnt/UDISK" `
  -v "H:/Ai projects/SonicPad/tests/portable-shell:/tests:ro" `
  -v "H:/Ai projects/SonicPad/tests/qml-stubs:/qmlstubs:ro" `
  -v "H:/Ai projects/SonicPad/artifacts/phase0b/build:/build" `
  -v "H:/Ai projects/SonicPad/artifacts/phase0c2/out:/out" `
  -v "H:/Ai projects/SonicPad/artifacts/rootfs-subset/usr/share/qtResource:/usr/share/qtResource:ro" `
  sp-ui:latest bash /tests/ui_runtime_entry.sh
```

CDP checks used [tests/portable-shell/cdp_nav_shot.py](../tests/portable-shell/cdp_nav_shot.py), [cdp_eval.py](../tests/portable-shell/cdp_eval.py) and [cdp_click.py](../tests/portable-shell/cdp_click.py). Evidence is in [frontend-runtime-routes.txt](../artifacts/phase0c2/frontend-runtime-routes.txt), [frontend-runtime-preheat.txt](../artifacts/phase0c2/frontend-runtime-preheat.txt), and [artifacts/phase0c2/out](../artifacts/phase0c2/out).

This integration uses Phase 0B hardware shims (for the vendor Django app) and does not represent physical printer hardware. The vendor frontend itself is unmodified; the CORS reverse proxy is an added compatibility shim because Moonraker's stock preflight allowlist lacks `CXSW-OS-LANG`.

### 4.4 Full-system Linux 4.9 test

Builder: [tools/c2_build_full_initramfs.sh](../tools/c2_build_full_initramfs.sh); boot script: [tools/c2_boot_kernel49_full.sh](../tools/c2_boot_kernel49_full.sh). The initramfs contains:
- busybox and device glibc 2.23 / libstdc++ / libz / libsodium libraries,
- the same CPython 3.12.16, site packages, Klipper/Moonraker sources, c_helper, dictionary,
- a test `/init` that starts Klipper (and Moonraker with provider `none`), probes `127.0.0.1:7125`, prints process/network diagnostics and powers off.

QEMU command used (approximately):

```bash
qemu-system-aarch64 -M virt -cpu cortex-a53 -smp 2 -m 2048 \
  -display none -monitor none -serial file:/root/c2/qemu49-full.log -no-reboot \
  -kernel /root/c2/kernel49/boot/vmlinuz-4.9.0-13-arm64 \
  -initrd /root/c2/initramfs49-full.cpio.gz \
  -append "console=ttyAMA0 earlycon=pl011,0x09000000 rdinit=/init"
```

Results are in [qemu-logs/qemu49-full.log](../artifacts/phase0c2/qemu-logs/qemu49-full.log): Python 3.12.16, SSL/SQLite and Klipper started on Debian 4.9.228; Moonraker was still initializing when the test window ended. Pre-seeding `moonraker-data/.moonraker.uuid` was needed in this entropyless offline VM; this is not expected to be necessary on the physical device. The exact vendor 4.9.191 kernel was not booted.

## 5. Physical-device installation (design only; not performed)

1. Copy a verified runtime release directory to `/mnt/UDISK/sonicpad-runtime/releases/<version>`.
2. Set `/mnt/UDISK/sonicpad-runtime/current` atomically.
3. Keep modern config/data under the runtime tree; do not modify `/usr/share/{klipper,klippy-env,moonraker,moonraker-env,creality-env}`.
4. Use distinct sockets/ports for side-by-side validation.
5. Add a CORS reverse proxy or equivalent allowlisting before letting the vendor frontend call modern Moonraker cross-origin.
6. Define a rollback procedure by repointing `current` and restarting only the modern services.
7. Revisit the UDISK recovery/factory-reset picture before relying on the runtime in production.

## 6. Key scripts and evidence

| Purpose | Path |
|---|---|
| Device baseline/clock probes (read-only) | [tools/c2_device_baseline.sh](../tools/c2_device_baseline.sh), [c2_device_baseline_part2.sh](../tools/c2_device_baseline_part2.sh), [c2_device_clock_probe.sh](../tools/c2_device_clock_probe.sh), [c2_device_clock_ctypes.sh](../tools/c2_device_clock_ctypes.sh), [c2_device_clock_repeat.sh](../tools/c2_device_clock_repeat.sh) |
| Wheel/system size checks | [tools/c2_sha256_inputs.sh](../tools/c2_sha256_inputs.sh), [tools/c2_runtime_bundle_size.sh](../tools/c2_runtime_bundle_size.sh) |
| Klipper dictionary | [tools/c2_build_linuxprocess_dict.sh](../tools/c2_build_linuxprocess_dict.sh) |
| Klipper/Moonraker import and startup tests | [tools/c2_klipper_import.sh](../tools/c2_klipper_import.sh), [tools/c2_klipper_batch_linux.sh](../tools/c2_klipper_batch_linux.sh), [tools/c2_start_klipper_live.sh](../tools/c2_start_klipper_live.sh), [tools/c2_start_moonraker.sh](../tools/c2_start_moonraker.sh) |
| WebSocket probe | [tools/c2_ws_probe.py](../tools/c2_ws_probe.py) |
| Runtime image | [proto/Dockerfile.runtime](../artifacts/phase0c2/proto/Dockerfile.runtime), [proto/start.sh](../artifacts/phase0c2/proto/start.sh) |
| Frontend integration | [tests/portable-shell/ui_runtime_entry.sh](../tests/portable-shell/ui_runtime_entry.sh), [nginx-moonraker-cors.conf](../tests/portable-shell/nginx-moonraker-cors.conf) |
| Full-system builder/boot | [tools/c2_build_full_initramfs.sh](../tools/c2_build_full_initramfs.sh), [tools/c2_boot_kernel49_full.sh](../tools/c2_boot_kernel49_full.sh) |
| Test evidence | [artifacts/phase0c2](../artifacts/phase0c2) |

**Physical-device caveat:** the exact target kernel 4.9.191, vendor glibc 2.23 and all hardware paths remain to be tested by the controlled physical validation plan. This guide intentionally stops short of installation on the device.
