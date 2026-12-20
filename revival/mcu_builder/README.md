# SonicPad MCU builder (Phase 2C hardened)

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
| `eligibility.py` | Verified board-profile matching plus separate structural/config/hardware/eligibility facts |
| `constants.py` | Pinned source release/commit/archive identity |
| `elfcheck.py` | Pure-Python ELF/vector/flash checks (does not rely on missing `readelf`) |
| `source.json` | Pinned source identity and requirements |
| `routing_proxy.py` | Targeted reverse proxy: rewrites only `get_server_url`'s compile URL/port to the local same-origin builder route |
| `bin/g++`, `bin/elf2uf2-aarch64` | Builder-owned RP2040 helper shim and pinned static ARM64 `elf2uf2` helper |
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
its compile base URL. `routing_proxy.py` sits in front of the vendor backend and
rewrites only that method's `klipper_complie_url`/`klipper_complie_port` to the
local same-origin builder route; every other method and response header passes
through. The lab acceptance test uses this proxy and never contacts the external
compile host. This is the targeted production integration; no unrelated
Creality service or frontend file is replaced.

Build identity is session-scoped: explicit cookie/`session_id` is authoritative;
the original cookie-less frontend legacy scope (source address + User-Agent)
resolves only when exactly one live session exists for that scope. Missing,
expired or ambiguous associations are rejected; there is no global latest-build
fallback. A repeated generation moves the session's current build and makes
older results/exports unaddressable.

Physical-flash eligibility is separate from build validity. `eligibility.py`
requires a verified board-specific profile (motherboard/MCU, flash/RAM,
bootloader, clock, interface/pins/baud, pinned source revision, effective config
and structural ELF/binary validity). `actual_hardware_validated` remains false
until a physical test.

The original MyClass `compileConfig` STM32 path is retained. The lab Qt shell
uses a compatible C++ implementation of the same `qtObject`/`compileConfig`
contract so it can run in the x86 lab without the vendor eglfs Qt platform;
the frontend and `main.qml` are unmodified.

## Build environment requirements

- Python 3.7+ standard library (private Python 3.12.16 is used on the target).
- GNU Make and a host `cpp`. Source extraction uses Python `tarfile`; GNU tar
  `--strip-components` is not required (stock BusyBox tar remains untouched).
- ARM cross-toolchain for STM32/LPC/SAM/SAMD and RP2040 (`arm-none-eabi-*`).
- AVR cross-toolchain for AVR (`avr-gcc`).
- For target ARM64, the builder-owned `bin/cpp` symlink points at vendor
  `arm-none-eabi-cpp`; no system file is modified.
- RP2040 uses the pinned static ARM64 `bin/elf2uf2-aarch64` helper through the
  narrow `bin/g++` shim; the vendor rootfs needs no host C++ compiler. The
  helper hash is recorded in `bin/elf2uf2-aarch64.sha256`.
- Complete Klipper source archive at the pinned hash in `source.json`.

## Running the lab image

```bash
cd revival
docker build --platform linux/amd64 -f mcu_builder/Dockerfile -t sp-mcu-builder:phase2c .
docker run --rm --platform linux/amd64 -p 127.0.0.1:8070:8070 sp-mcu-builder:phase2c
```

The target ARM64 path uses the vendor ARM/AVR toolchains and private Python
3.12 runtime from the runtime bundle; it is verified target-equivalent under
QEMU (36/38 profiles) and awaits the separately approved physical experiment.

For a device package, set `MCU_BUILDER_*` environment variables to the
versioned UDISK paths and keep source/toolchains outside the active printing
runtime. Builds extract a fresh workspace and never modify the installation
source tree. A failed build publishes no output; each successful build has a
unique UUID directory with validation manifest and SHA-256 hashes.
