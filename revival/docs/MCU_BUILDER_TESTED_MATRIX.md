# MCU Builder Tested Support Matrix (Phase 2B)

**Date:** 2026-12-20  
**Builder source:** pinned Klipper v0.14.0, commit `c9559fa04ec6b11fb1a9a1610903546319fcf310`, archive SHA-256 `ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03`.  
**Basis:** full profile coverage build (`coverage-builds/all-profiles.json`) run against `sp-mcu-builder:phase2b`, plus the 15-test automated regression suite and the original-UI integration runs.

## 1. Summary

The builder defines **38 MCU profiles** across **six families**. A full coverage build was run for every profile:

- **32 / 38 profiles built and passed validation.**
- **6 / 38 profiles failed because the pinned Klipper v0.14.0 image exceeds the device flash size.** No output is published for a failed build.
- The priority target, **Ender-3 S1 Plus / STM32F401**, passes offline build and the complete original-UI Generate → Export workflow.
- All results are **offline build results**. No physical flashing was performed.

## 2. Family coverage

| Family | Profiles | Built successfully | Failed | Notes |
|---|---:|---:|---:|---|
| STM32 | 13 | 12 | 1 | F042 exceeds its 32 KiB flash even without a bootloader |
| AVR | 10 | 6 | 4 | 32 KiB/16 KiB AVR models exceed flash with v0.14; 64 KiB+ models pass |
| ATSAMD | 7 | 6 | 1 | SAMD21E15 (32 KiB) exceeds flash |
| ATSAM | 5 | 5 | 0 | SAM3X/SAM4/SAME70 profiles; original UI data was empty, so these are explicit upstream-supported additions |
| LPC176x | 2 | 2 | 0 | LPC1768/LPC1769 |
| RP2040 | 1 | 1 | 0 | Lab x86 builder includes host `g++`; target-device host helper still required |
| **Total** | **38** | **32** | **6** | |

## 3. STM32 matrix

| Profile | MCU | Original UI model | Tested result |
|---|---|---|---|
| STM32F103 | `stm32f103xe` | Yes | **PASS** |
| STM32F207 | `stm32f207xx` | Yes | **PASS** |
| STM32F401 | `stm32f401xc` | Yes | **PASS** — priority Ender-3 S1 Plus target |
| STM32F405 | `stm32f405xx` | Yes | **PASS** |
| STM32F407 | `stm32f407xx` | Yes | **PASS** |
| STM32F429 | `stm32f429xx` | Yes | **PASS** |
| STM32F446 | `stm32f446xx` | Yes | **PASS** |
| STM32F031 | `stm32f031x6` | Yes | **PASS** |
| STM32F042 | `stm32f042x6` | Yes | **FAIL** — `.text` overflow; no bootloader still over by 6,076 bytes |
| STM32F070 | `stm32f070xb` | Yes | **PASS** |
| STM32F072 | `stm32f072xb` | Yes | **PASS** |
| STM32H743 | `stm32h743xx` | Yes | **PASS** |
| STM32H750 | `stm32h750xx` | Yes | **PASS** |

The STM32F401 target was separately verified with the original UI and with the vendor aarch64 Klipper v0.14.0 build in Phase 2; the Phase 2B final UI build used the Debian x86 builder image.

### Ender-3 S1 Plus final offline build

| Field | Value |
|---|---|
| Build ID | `4e52e211c5f94db59bc3db20a9940137` |
| Selection | STM32F401, 64 KiB bootloader, USART1 PA10/PA9, 250000 baud, 8 MHz crystal |
| MCU | `stm32f401xc` |
| ELF entry / `.text` | `0x8010000` / `0x8010000` |
| Application address | `0x8010000` (flash base `0x8000000` + 65536) |
| Flash limit | 196,608 bytes (192 KiB after bootloader) |
| Binary | `klipper.bin`, 43,812 bytes |
| Binary SHA-256 | `e81b9a4fdc78a637c7f36d8f0c7c839411a52d0f6cd11581dff24d9f11d50aa5` |
| ELF SHA-256 | `6f631770de990888f61afdedb0c8c2e929eb16797716295c926a2879efe97879` |
| Vector SP / reset | `0x20010000` / `0x8016d41` |
| Version | `v0.14.0+c9559fa` (embedded verified) |
| Exported USB copy | SHA-256 identical to build output |

Physical-flash eligibility for this target is **true only for the verified 8 MHz crystal configuration** and remains separate from the offline build capability. Actual flashing was not tested.

## 4. AVR matrix

| Profile | MCU | Original UI model | Result |
|---|---|---|---|
| ATmega2560 | `atmega2560` | Yes | **PASS** (including the exact UI-generated configuration) |
| ATmega1280 | `atmega1280` | Yes | **PASS** |
| AT90USB1286 | `at90usb1286` | Yes | **PASS** |
| AT90USB646 | `at90usb646` | Yes | **PASS** |
| ATmega32U4 | `atmega32u4` | Yes | **FAIL** — flash overflow |
| ATmega1284P | `atmega1284p` | Yes | **PASS** |
| ATmega644P | `atmega644p` | Yes | **PASS** |
| ATmega328P | `atmega328p` | Yes | **FAIL** — flash overflow |
| ATmega328 | `atmega328` | Yes | **FAIL** — flash overflow |
| ATmega168 | `atmega168` | Yes | **FAIL** — flash overflow |

Final UI AVR build: `klipper.elf.hex`, 125,735 bytes, SHA-256 `1bccf0950e2d5c93dec5f49278f12d0612bc0f27a5140be25edf595f339a7963`; exported USB copy matched. Physical-flash eligibility remains false for the generic AVR configs because no specific board clock/source was verified.

## 5. ATSAMD matrix

| Profile | MCU | Result |
|---|---|---|
| SAMD21G18 | `samd21g18a` | **PASS** |
| SAMD21E18 | `samd21e18a` | **PASS** |
| SAMD21E15 | `samd21e15a` | **FAIL** — 32 KiB flash overflow |
| SAMD51G19 | `samd51g19a` | **PASS** |
| SAMD51J19 | `samd51j19a` | **PASS** |
| SAMD51N19 | `samd51n19a` | **PASS** |
| SAMD51P20 | `samd51p20a` | **PASS** |

## 6. ATSAM, LPC176x and RP2040

| Family | Profile | Result |
|---|---|---|
| ATSAM | SAM3X8E (`sam3x8e`) | **PASS** |
| ATSAM | SAM3X8C (`sam3x8c`) | **PASS** |
| ATSAM | SAM4S8C (`sam4s8c`) | **PASS** |
| ATSAM | SAM4E8E (`sam4e8e`) | **PASS** |
| ATSAM | SAME70Q20B (`same70q20b`) | **PASS** |
| LPC176x | LPC1768 (`lpc1768`) | **PASS** |
| LPC176x | LPC1769 (`lpc1769`) | **PASS** |
| RP2040 | RP2040 (`rp2040`) | **PASS** — `klipper.uf2`; lab x86 host `g++` required for `elf2uf2` |

## 7. What “PASS” means

Every successful profile build passes:

1. pinned-source SHA-256 verification;
2. fresh unique workspace extraction of the complete source (including `lib/`);
3. `make olddefconfig` and effective-config validation of MCU, bootloader, flash size, RAM, clock and communication interface;
4. `make clean` followed by a fresh compile;
5. ELF validation: 32-bit ARM/AVR machine, `.text`/entry address, vector table SP/reset bounds, flash limit;
6. firmware size/hash and embedded version metadata;
7. manifest publication only after all checks.

No success means “physically flashed” or “boot-tested”.

## 8. Profile availability vs original UI

- **Implemented profiles** are selectable through the builder’s validated `.config` contract; the original UI menu data was not replaced. The original UI still has its own original model lists.
- **ATSAM** profiles are extra builder support because the original embedded UI `ATSAM` object was empty; they are not presented as reconstructed original UI labels.
- **GD32F303, PRU, LINUX and SIMU** were not implemented: their original UI entries were empty / architecture-only and no verified local toolchain/source combination was established in this phase.
- **Historical prebuilt firmware** assets (32 files) remain separate; they are not relabeled as v0.14 output. Their board mapping was not inferred.

## 9. Remaining limitations

1. Six profiles do not fit the pinned Klipper v0.14.0 flash limits: STM32F042, ATmega32U4, ATmega328P, ATmega328, ATmega168 and SAMD21E15. The builder rejects them by compile failure and publishes no binary. Linker evidence is in `revival/artifacts/phase2b/coverage-failures.txt`; supporting those would require a different source version or a deliberate feature-reduction design, which would conflict with the pinned v0.14 requirement unless separately approved.
2. No physical flashing or boot test was performed. Only the STM32F401/8 MHz target has authoritative crystal evidence for flash eligibility.
3. RP2040 passes in the lab image because it includes Debian host `g++`; the stock SonicPad rootfs does not. The target package needs an aarch64 host C++ compiler or a pinned prebuilt `elf2uf2` helper.
4. The original vendor `qt-browser` could not run offscreen in the lab because its Qt platform build only exposes `eglfs`; the integration prototype uses the original frontend bundle and `main.qml` with a compatible lab `MyClass` implementation of the same WebChannel/`compileConfig` contract. The original frontend and export routes were not modified.
5. Production cutover still needs a targeted override of the vendor `get_server_url` response (or equivalent local URL configuration) so the original non-STM32 branch calls the local builder. The lab compatibility backend demonstrated this; no live service replacement was performed.
