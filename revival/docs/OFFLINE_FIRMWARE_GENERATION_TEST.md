# Offline Firmware Generation Test

**Date:** 2026-12-20  
**Environment:** disposable arm64 vendor-rootfs copies in WSL/Linux chroot; vendor `arm-none-eabi-gcc 6.3.1`, `avr-gcc 5.4.0`, GNU Make 4.3 and Python 3.7.8; host validation with `readelf`.  
**No device writes, no physical flashing, no printer commands, no service changes.**

## 1. Test setup

The official 54.20 rootfs was extracted fresh from the SWU. The current custom V1.11.04 rootfs was decrypted from the verified Phase 1 backup for analysis only. Builds ran in disposable copies/chroots so the stock extraction and the device were not modified.

The test configuration was the Ender-3 S1 Plus target:

```text
CONFIG_MACH_STM32=y
CONFIG_MACH_STM32F401=y
CONFIG_STM32_FLASH_START_10000=y
CONFIG_STM32_SERIAL_USART1=y
CONFIG_SERIAL_BAUD=250000
```

This means STM32F401 (`stm32f401xc`), **64 KiB bootloader**, **USART1 PA10/PA9**, **250000 baud**, low-level options off. The bootloader/interface/baud are supported by the official Ender-3 S1 Plus config comment and the live Klipper MCU status (`SERIAL_BAUD=250000`, `RESERVE_PINS_serial=PA10,PA9`). The prototype uses the UI default **8 MHz** crystal; the live status exposes only the 84 MHz core clock and crystal pins PH0/PH1, so the 8 MHz reference still needs board-schematic confirmation before a real flash.

## 2. Results summary

| Test | Source tree | Result | Binary |
|---|---|---|---|
| T1 official 54.20 build | Klipper 0.11.0 vendor fork; `lib` present | **PASS** | `klipper.bin` 23,284 B, SHA-256 `4fb8106a68ca020deb4f10edf057c1744509f0ff5564ad4adea7ed7af9e2bcca` |
| T2 current custom V1.11.04 as installed | Klipper v0.13.0-656; `lib` absent, `cpp` absent | **FAIL** before compilation | none |
| T3 current custom with `lib` restored from Git objects | Klipper v0.13.0-656; `lib` restored; `cpp` still absent | **FAIL** at link preprocessing (`cpp`) | none |
| T4 T3 with `cpp` shim | Klipper v0.13.0-656; `lib` + shim | **PASS** | `klipper.bin` 34,156 B, SHA-256 `2e78d3354cb1448867848045c55e02c76cf99be9b0585ed2734c6c8fa01b4513`; version `v0.13.0-656-g4cc47cf5` |
| T5 pinned Klipper v0.14.0 prototype | v0.14.0 commit `c9559fa`; `cpp` shim; vendor toolchain | **PASS** | `klipper.bin` 36,444 B, SHA-256 `23c75bec917533dd98f755fbb501b7ab2b90e69b476011ea01d3838befeb4e3a`; version `v0.14.0+c9559fa-20261220_085341-<workstation>` |

All passing ELF files are ELF32 ARM executables with entry point **`0x8010000`**, consistent with the 64 KiB bootloader offset. The vendor rootfs lacks `readelf`; `scripts/check-gcc.sh` printed a non-fatal warning for every build, but the binary generation returned success.

## 3. Detailed results

### T1 — Official 1.0.6.54.20 local build

Command shape inside a disposable official rootfs:

```sh
export PATH=/usr/share/gcc-arm-none-eabi/bin:/usr/share/avr-gcc/bin:/usr/bin:/bin
cd /usr/share/klipper
make olddefconfig
make clean
make -j6
```

Observed result:

```text
Version: ?-20261220_081634-<workstation>
Linking out/klipper.elf
Creating bin file out/klipper.bin
build_rc=0
```

- Klipper source: official vendor fork, upstream release line **0.11.0**, Creality package recipe `PKG_VERSION:=0.1.98`.
- Toolchain: `arm-none-eabi-gcc` 6.3.1, vendor rootfs Python 3.7.8.
- `out/klipper.bin`: **23,284 bytes**, SHA-256 `4fb8106a68ca020deb4f10edf057c1744509f0ff5564ad4adea7ed7af9e2bcca`.
- ELF: ARM, entry `0x8010000`.
- Version string is `?` because the official rootfs has no Git metadata or `klippy/.version`.

### T2 — Current custom V1.11.04 as installed

- `/usr/share/klipper` is 37 MiB / 1,052 files; `/usr/share/klipper/lib` is absent.
- `cpp` is absent; only `arm-none-eabi-cpp` exists.
- The UI/backend/Qt binaries are byte-identical to official 54.20.

Build failed immediately:

```text
python3: can't open file 'lib/kconfiglib/olddefconfig.py': [Errno 2] No such file or directory
make: *** [Makefile:114: olddefconfig] Error 2
```

Even when a prepared `.config` is supplied, the backend-equivalent `make clean && make -j6` path fails:

```text
python3: can't open file 'lib/kconfiglib/genconfig.py': [Errno 2] No such file or directory
make: *** [Makefile:111: out/autoconf.h] Error 2
```

No binary was generated. This is the current-installation regression.

### T3/T4 — Custom source with local Git objects restored

The custom Klipper `.git` tracks `lib` in HEAD and marks 1,301 files as `skip-worktree`; the Git pack contains the objects. On a **disposable copy**, the files were restored from the existing Git objects (no network), then the build was retried.

- With `lib` restored but no `cpp`: failed with `make: cpp: No such file or directory` at `out/src/generic/armcm_link.ld`.
- After adding a `cpp` shim to the vendor toolchain bin directory: build succeeded.

Result:

```text
Version: v0.13.0-656-g4cc47cf5
Linking out/klipper.elf
Creating bin file out/klipper.bin
custom_restored_cpp_build_rc=0
```

- Binary: **34,156 bytes**, SHA-256 `2e78d3354cb1448867848045c55e02c76cf99be9b0585ed2734c6c8fa01b4513`.
- ELF entry: `0x8010000`.
- This is a controlled repair test only; no device file was restored, and no `cpp` shim was installed on the device.

### T5 — Klipper v0.14.0 prototype

Source: pinned `klipper-v0.14.0.tar.gz`, SHA-256 `ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03`, commit `c9559fa04ec6b11fb1a9a1610903546319fcf310`. The same vendor ARM toolchain and chroot were used; a `cpp` shim was required. The prototype tool added `klippy/.version` with `v0.14.0+c9559fa`.

Command (host-side, no device):

```text
python3 c4_phase2_build_mcu.py \
  --build-root <disposable-arm64-rootfs-with-v0.14.0> \
  --config <stm32f401-64k-usart1.config> \
  --out-dir <new-output-dir> \
  --version "v0.14.0+c9559fa"
```

Result:

```text
status: ok
version: v0.14.0+c9559fa-20261220_085341-<workstation>
klipper.bin: 36,444 bytes
SHA-256: 23c75bec917533dd98f755fbb501b7ab2b90e69b476011ea01d3838befeb4e3a
klipper.elf: 474,048 bytes
ELF entry: 0x8010000
```

The output is a valid ARM ELF/bin pair from the pinned v0.14.0 source. This is an **offline build prototype**, not an installed UI integration and not a physical flash.

## 4. Prebuilt comparison

The official and custom rootfs both contain 32 prebuilt firmware files (983,354 bytes (~0.94 MiB)), including `klipper_401_v02.bin` at 21,440 bytes. The local compiled STM32F401 images differ in size/hash from that prebuilt file. No authoritative configuration mapping for the prebuilt file was found, so it was not used as proof of the Ender-3 S1 Plus build settings or as a substitute for the Generate path.

## 5. Source-version identification

| Target | Source identification | Exactness |
|---|---|---|
| Official 1.0.6.54.20 | `docs/Releases.md` identifies **Klipper 0.11.0**; Creality OpenWrt package recipe labels `0.1.98`; 120 non-lib files differ from upstream v0.11.0, with 31 vendor extras | **Precise upstream base 0.11.0; exact vendor commit unavailable** (no `.git`/version metadata) |
| Current custom V1.11.04 | Git checkout `4cc47cf5`; `git describe` = **`v0.13.0-656-g4cc47cf5`** | **Exact** |
| Modern host / prototype | Pinned v0.14.0 tarball and commit **`c9559fa04ec6b11fb1a9a1610903546319fcf310`** | **Exact** |
| Official build output | Build string `?` | Version metadata missing in original tree |

## 6. What remains unproven

- The tests were **chroot/backend-equivalent**, not clicks through the original UI.
- No physical flashing, USB export, printer command, MCU reset, or service restart was performed.
- The Ender-3 S1 Plus **8 MHz crystal** setting used by the prototype has not been confirmed from a board schematic; it remains a required pre-flash check.
- Only STM32F401 was compiled in this phase; the other supported families remain unverified locally.
- The remote compile service was not contacted and is not required by the proposed offline architecture.
