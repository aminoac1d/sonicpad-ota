# Board Eligibility Matrix — Phase 2C

**Date:** 2026-12-20  
**Builder source:** Klipper v0.14.0, commit `c9559fa04ec6b11fb1a9a1610903546319fcf310`, archive SHA-256 `ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03`.

## 1. Eligibility is now four separate decisions

The Phase 2B `flash_eligible = bool(crystal_verified)` shortcut was removed. Each build manifest now reports:

| Field | Meaning |
|---|---|
| `structural_binary_valid` | ELF/machine/entry/vector/flash checks passed. |
| `effective_config_valid` | Kconfig-resolved MCU, flash/RAM, clock, bootloader, interface and baud matched the requested profile. |
| `known_board_profile_matched` | The build matches a verified, exact motherboard profile (MCU variant, flash/RAM, bootloader, clock, pins/interface, baud, low-level option, pinned source revision and archive). |
| `actual_hardware_validated` | A physical device/boot test has been performed. **Always `false` in Phase 2C.** |
| `physical_flash_eligible` | `structural_valid AND known_board_profile_matched`. It is a pre-flash eligibility decision, not proof of hardware validation. |

A 8 MHz crystal alone does **not** make an arbitrary STM32F401 build eligible. For example, a 16 KiB bootloader, USB interface, different flash geometry, low-level options enabled, or a different Klipper source revision fails the known-board match. This is covered by an automated regression test.

## 2. Verified board profile

| Field | Verified value |
|---|---|
| Board profile ID | `ender3_s1_plus_cr_fdm_v24s1_301_stm32f401_64k` |
| Motherboard | Creality Ender-3 S1 Plus, `CR-FDM-V24S1-301` |
| MCU / variant | STM32F401 / `stm32f401xc` |
| Flash base / size | `0x08000000` / 262,144 B (256 KiB) |
| RAM start / size | `0x20000000` / 65,536 B (64 KiB) |
| Bootloader offset | `0x10000` (64 KiB) |
| Clock reference | External 8 MHz HSE crystal; 84 MHz core |
| Interface / pins | Serial, USART1, PA10/PA9, 250000 baud |
| Low-level options | Off |
| Source revision | Klipper v0.14.0, commit `c9559fa…`, archive `ab4d61a9…` |

Evidence for the board profile:

1. Creality's official Ender-3S1 F401 board variant (`MARLIN_CREALITY_STM32F401RC`) uses `HSE_VALUE = 8000000U` and a PLL derived from HSE; the eight official STM32F401 prebuilt images in the SonicPad firmware tree program `RCC->PLLCFGR = 0x07412A04`, uniquely consistent with 8 MHz HSE at 84 MHz core.
2. Creality's Ender-3 S1 Plus download/parts identify the mainboard as `V24S1_301` / STM32F401.
3. The builder's validated effective config and ELF checks confirm the bootloader address, application entry, vector location, flash limits, RAM geometry and version metadata for the final F401 build.

Confidence is high for the clock/source combination. No board schematic or physical measurement was available in this phase, and **no physical flash or boot test was performed**.

## 3. Current eligibility matrix

**Build coverage uses the target-equivalent ARM64 vendor environment** (vendor `arm-none-eabi-gcc 6.3.1`, `avr-gcc 5.4.0`, private Python 3.12.16, complete pinned source, builder `cpp` shim, pinned ARM64 `elf2uf2` helper), not only x86.

| Family | Implemented profiles | ARM64 vendor build success | Physical flash eligibility |
|---|---:|---:|---|
| STM32 | 13 | 12 (STM32F042 fails flash size) | **Only the verified Ender-3 S1 Plus F401 8 MHz/64 KiB/USART1 profile**; other STM32 profiles: no verified board profile |
| AVR | 10 | 10 | None yet (no verified board/clock profile) |
| ATSAMD | 7 | 6 (SAMD21E15 fails flash size) | None yet |
| ATSAM | 5 | 5 | None yet (extra builder support; original UI list was empty) |
| LPC176x | 2 | 2 | None yet |
| RP2040 | 1 | 1 | None yet |
| **Total** | **38** | **36** | **1 board profile** |

The two remaining build failures under the canonical vendor toolchain are **STM32F042** (linker overflow 5,202 B) and **SAMD21E15** (overflow 7,174 B). They are reported as build failures, with no published output. See `BOARD_ELIGIBILITY_MATRIX.md` section 5 for the comparison with the x86 lab toolchain.

## 4. Separation for supported families

- A successful `klipper.bin`/`klipper.elf.hex`/`klipper.uf2` for STM32F103, AVR, ATSAMD, ATSAM, LPC176x or RP2040 means **structurally valid and effectively configured for that family**. It does **not** mean “safe to flash this printer board”; a matching board-specific profile is still required.
- Existing historical/prebuilt firmware assets are not automatically eligible and are not relabeled as v0.14 output.
- Actual hardware validation remains a separate future phase. The only target with a verified board profile is the Ender-3 S1 Plus STM32F401 8 MHz configuration.

## 5. Toolchain effect on eligibility/build coverage

Phase 2B x86 Debian GCC 12.2.1 failed six profiles: STM32F042, ATmega32U4, ATmega328P, ATmega328, ATmega168 and SAMD21E15. Under the canonical ARM64 vendor GCC 6.3.1 environment, the four small AVR profiles now build successfully; only STM32F042 and SAMD21E15 still exceed flash. This confirms that toolchain selection is part of production compatibility and must be pinned with the builder.

The builder documents the remaining overflows and does not silently remove features to force a fit.

## 6. Evidence

- `revival/artifacts/phase2c/arm64-coverage/all-profiles.json` — 38 profile results under ARM64 target-equivalent environment.
- `revival/artifacts/phase2c/arm64-coverage/STM32F042.failure.log` — 5,202-byte overflow.
- `revival/artifacts/phase2c/arm64-coverage/ATSAMD_SAMD21E15.failure.log` — 7,174-byte overflow.
- `revival/artifacts/phase2c/combined-rootfs/fit.json` — verified combined rootfs and merged F401 build evidence.
- `revival/artifacts/phase2c/size-comparison/` — compiler/config/section/map comparison.
- `revival/mcu_builder/eligibility.py` — board profile and separated eligibility logic.
