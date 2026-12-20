# SonicPad MCU builder (Phase 2B prototype)

This directory contains the production-oriented offline MCU builder used by
the original SonicPad `Printer Firmware Tools` frontend. It runs a local build
against the pinned Klipper v0.14.0 source instead of the removed vendor
`/usr/share/klipper` build tree.

## Components

| Path | Purpose |
|---|---|
| `core.py` | Fresh-workspace build engine, effective-Kconfig validation, ELF/vector/flash validation, atomic publish |
| `service.py` | Localhost HTTP service preserving the original `/settings/printer/bin/` and `/api/feedback/update_klipper_bin/` contracts |
| `profiles.py` | Original UI/known Klipper MCU profiles and validation data |
| `elfcheck.py` | Pure-Python ELF/vector/flash checks (does not rely on missing `readelf`) |
| `source.json` | Pinned source identity and requirements |
| `sources/klipper-v0.14.0.tar.gz` | Complete pinned Klipper source (including `lib/`) |
| `Dockerfile` | Isolated x86 lab image with ARM/AVR toolchains, `cpp`, `g++` and the source |

## Contract preserved for the original UI

The service accepts the original frontend requests:

```text
POST /settings/printer/bin/
{"method":"async_complie_klipper","params":{"config_text":"...","dn":"..."}}

GET /settings/printer/bin/?method=get_complie_klipper_result
{"code":"0000","data":{"status":"success","config_url":"<validated klipper.bin>"}}

POST /settings/printer/bin/
{"method":"copy_printer_binary_to_disk","params":{"url":"<validated output>","u_path":"/mnt/exUDISK"}}
```

The original non-STM32 frontend branch uses
`/api/feedback/update_klipper_bin/`; the service implements the same local
build behind that path and returns `config_url`.

The original UI uses `get_server_url` from `/settings/machine_info/` to choose
its compile base URL. Production integration must override that method (or its
`url_env.yaml` configuration) to return the local builder. The isolated lab
compatibility backend demonstrates this; it is not a live service replacement.

The original MyClass `compileConfig` STM32 path is retained. The lab Qt shell
uses a compatible C++ implementation of the same `qtObject`/`compileConfig`
contract so it can run in the x86 lab without the vendor eglfs Qt platform;
the frontend and `main.qml` are unmodified.

## Build environment requirements

- Python 3.7+ standard library.
- GNU Make, tar, Python, host `cpp`.
- ARM cross-toolchain for STM32/LPC/SAM/SAMD and RP2040 (`arm-none-eabi-*`).
- AVR cross-toolchain for AVR (`avr-gcc`).
- Host `g++` only for RP2040's `elf2uf2` helper. The vendor rootfs lacks a
  host C++ compiler; the lab builder image includes it. A target-device
  package needs either an aarch64 host `g++` or a pinned prebuilt helper.
- Complete Klipper source archive at the pinned hash in `source.json`.

## Running the lab image

```bash
cd revival
docker build --platform linux/amd64 -f mcu_builder/Dockerfile -t sp-mcu-builder:phase2b .
docker run --rm --platform linux/amd64 -p 127.0.0.1:8070:8070 sp-mcu-builder:phase2b
```

For a device package, set `MCU_BUILDER_*` environment variables to the
versioned UDISK paths and keep source/toolchains outside the active printing
runtime. Builds extract a fresh workspace and never modify the installation
source tree. A failed build publishes no output; each successful build has a
unique UUID directory with validation manifest and SHA-256 hashes.
