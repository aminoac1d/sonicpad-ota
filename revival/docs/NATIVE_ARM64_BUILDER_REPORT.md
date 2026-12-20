# Native ARM64 Builder Report — Phase 2C Preparation

**Date:** 2026-12-20  
**Status:** Target-equivalent ARM64 implementation and verification completed offline. **No command was run on the real SonicPad in Phase 2C.** No flashing, printer command, service change, reboot or persistent installation occurred.

## 1. Target environment

A disposable copy of the official 54.20 rootfs was used under `qemu-aarch64` user emulation. Its relevant stock components are:

- aarch64 vendor `arm-none-eabi-gcc` **6.3.1** (GNU Tools for ARM Embedded Processors 6-2022-q4-major) and `arm-none-eabi-cpp`;
- aarch64 vendor `avr-gcc` **5.4.0**;
- GNU Make 4.3 (aarch64);
- BusyBox 1.27.2 userland, including a BusyBox `tar` without GNU `--strip-components`;
- system Python 3.7.8 (not used by the builder);
- **no host `cpp` and no host `g++`**;
- vendor Klipper/Moonraker trees removed only in the disposable experiment, not in the real rootfs.

The builder runs with the **private Python 3.12.16 runtime** already produced for the modern printing runtime. The pinned complete Klipper v0.14.0 source archive is the same one used in Phase 2B.

## 2. Target adaptations made

1. **Pure-Python source extraction** (`core.py`): removed the GNU-tar-only `--strip-components=1` dependency. The builder uses Python `tarfile`, strips the archive's single top-level directory itself, rejects traversal/absolute links and applies the safe extraction filter. This works with private Python 3.12 and avoids modifying or replacing BusyBox tar.
2. **Builder-owned `cpp` shim**: `mcu_builder/bin/cpp` is a symlink to the vendor `arm-none-eabi-cpp`. No file under `/usr/bin` is changed. The builder's toolchain path puts its own `bin/` first.
3. **Target-native RP2040 helper**: the stock rootfs lacks host `g++`. Klipper uses `g++` only for `lib/elf2uf2/main.cpp`. A pinned ARM64 static `elf2uf2` helper was built from the pinned Klipper source and is shipped as `mcu_builder/bin/elf2uf2-aarch64` (1,011,368 B, SHA-256 `e19178a61219ffc45e104efb312f060535eebbbc6ba79db52cd0187fce8b2269`). A `mcu_builder/bin/g++` shim satisfies only that exact elf2uf2 rule and fails explicitly for any other invocation. The shim is builder-owned and does not replace a system compiler.
4. **No reliance on x86-only tools** for target verification: ELF validation is pure Python; no `readelf` is needed. The vendor rootfs has no `readelf`, and the builder passed all structural checks without it.
5. **Private runtime `/opt` layout**: builder package and pinned source are installed under `/opt/sonicpad-mcu-builder`; private Python 3.12 comes from the runtime archive. The real system files are untouched.

The target-equivalent chroot uses the same vendor toolchains, private runtime, source and builder code that the proposed target package would use. Emulation is a CPU instruction translation under QEMU, not the physical SonicPad; the first native physical run remains a separate approved experiment.

## 3. ARM64 profile verification

Command (in the disposable target chroot, with private Python 3.12 and vendor toolchains):

```bash
/opt/sonicpad-runtime/sonicpad-runtime/python/bin/python3.12 \
  /opt/sonicpad-mcu-builder/build_all_profiles.py
```

Result: **38 profiles attempted, 36 succeeded, 2 failed, 2676.1 s (~44.6 min)** under QEMU.

| Family | Success / total | Failures |
|---|---:|---|
| STM32 | 12 / 13 | STM32F042 — flash overflow 5,202 B |
| AVR | **10 / 10** | none |
| ATSAMD | 6 / 7 | SAMD21E15 — flash overflow 7,174 B |
| ATSAM | 5 / 5 | none |
| LPC176x | 2 / 2 | none |
| RP2040 | 1 / 1 | none (pinned ARM64 `elf2uf2` helper used) |
| **Total** | **36 / 38** | 2 |

Compared with Phase 2B's x86 Debian GCC 12.2.1 coverage (32/38), the canonical vendor toolchain removes four AVR flash failures (ATmega32U4, ATmega328P, ATmega328, ATmega168). This is a material production benefit and supports using the vendor toolchain rather than the Debian x86 toolchain.

The two remaining failures have actual linker evidence in `revival/artifacts/phase2c/arm64-coverage/`. No output is published for a failure.

### Individual F401 evidence

- Target-equivalent ARM64 builder, F401 Ender-3 S1 Plus config: **219.8 s**, `klipper.bin` 36,440 B, SHA-256 `40c2b65ff551cbf1eea93aac4d0a6f6a0211ad21037875b8a299ea0bbc7d768e`; validation entry `0x8010000`, `.text` `0x8010000`, flash limit 196,608 B, vector SP `0x20010000`, reset `0x801266d`, version `v0.14.0+c9559fa`.
- Combined rootfs regeneration (simulated UDISK loss, below): **251.5 s**, `klipper.bin` 36,444 B, SHA-256 `cac34d78c16d176ad6379cfd99053a1b1b098f4b0b14e9e3a04937444b8687a7`; same source/toolchain/config and board-profile match. The small 4-byte size difference between two same-toolchain builds is discussed in `FIRMWARE_SIZE_COMPARISON.md`.
- Both builds report `structural_binary_valid=true`, `effective_config_valid=true`, `known_board_profile_matched=true`, `actual_hardware_validated=false`, `physical_flash_eligible=true` for the verified Ender-3 S1 Plus 6.3.1 toolchain/profile.

## 4. Private Python runtime and system isolation

- The private Python 3.12.16 aarch64 binary (~45.8 MB) was extracted from the modern runtime archive; it ran successfully under target emulation and built all profiles.
- Builder package/source is under `/opt/sonicpad-mcu-builder`, not in vendor system directories.
- The `cpp` symlink and `g++` shim are in the builder-owned `bin/` directory; both only redirect to the vendor `arm-none-eabi-cpp` or the pinned static helper.
- The real official rootfs and all system files remain untouched. The experiment chroot is disposable.

## 5. Remaining limitations

1. Target-equivalent validation was performed under QEMU, not on physical SonicPad hardware; native timing, thermal and memory measurements require the approved experiment in `NATIVE_BUILDER_TEST_PLAN.md`.
2. The static ARM64 `elf2uf2` helper is built from pinned Klipper source with Ubuntu `aarch64-linux-gnu-g++` 15.2.0 and is checked by SHA-256; this is a host build helper, not target MCU firmware. A future rebuild of the helper needs its own reproducibility pin.
3. STM32F042 and SAMD21E15 still exceed flash even with the vendor toolchain; safely supporting them needs a source/version change or feature reduction, not a silent configuration cut.
4. The physical device did not run the builder in this phase; no device writes/execution occurred.
