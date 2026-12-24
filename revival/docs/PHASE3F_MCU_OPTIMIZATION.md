# Phase 3F — small-flash MCU engineering (STM32F042 and SAMD21E15)

**Date:** 2026-12-24  
**Scope:** offline source/build analysis only; no physical device, USB, printer or
bootloader was touched.  
**Pinned source:** Klipper `v0.14.0`, commit
`c9559fa04ec6b11fb1a9a1610903546319fcf310`, archive SHA-256
`ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03`.  
**Toolchain:** vendor ARM Embedded GCC 6.3.1 under QEMU user-mode (same
AArch64 vendor toolchain used by the target builder).  
**Machine-readable evidence:**
[small-flash-audit.json](../artifacts/phase3f/small-flash-audit.json).  
**Reproducer:**
[phase3f_small_flash_audit.py](../tools/phase3f_small_flash_audit.py).

## 1. Decision

**Neither STM32F042 nor SAMD21E15 is a BootGuide printer board.** The generated
50-model catalog contains no F042 or SAMD21E15 chip entry; both are generic MCU
profiles inherited from the earlier all-profile builder coverage. They remain
**default full-featured profiles that fail closed** when the pinned source
cannot fit. No generic unknown-board profile was silently converted to a
reduced-feature build.

The audit did prove a safe *engineering path*: the upstream-supported
limited-code-size feature reduction used by Klipper's own
`test/configs/stm32f042.config` makes both targets fit with the pinned source
and vendor toolchain. Those builds are recorded as **candidate evidence only**,
not as enabled printer profiles: there is no verified board wiring, bootloader
or thermal-safety manifest for either generic target. Enabling them would
require a real board identity/feature manifest and physical validation.

## 2. What was already true in pinned Klipper v0.14.0

The following are pinned-source facts, not assumptions:

- `src/Kconfig:202-289` defines the optional-feature menu gated by
  `HAVE_LIMITED_CODE_SIZE`. Every option is `default y`.
- `src/stm32/Kconfig:18` and `src/atsamd/Kconfig:17` select
  `HAVE_LIMITED_CODE_SIZE` when `FLASH_SIZE < 0x10000`.
- `src/stm32/Makefile:21` and `src/atsamd/Makefile:10` add `-Os` for
  `CONFIG_HAVE_LIMITED_CODE_SIZE`. The baseline build already used `-Os`;
  this phase did **not** add LTO, change source, or change linker geometry.
- `src/stm32/Kconfig:221-223` declares 32 KiB flash for `MACH_STM32F042`
  (`0x8000`) and `src/stm32/Kconfig:245` declares 6 KiB SRAM (`0x1800`).
  With the 8 KiB `STM32_FLASH_START_2000` bootloader, the usable application
  budget is 24,576 B (`0x6000`); the ELF validator reports that boundary.
- `src/atsamd/Kconfig:112-130` declares 32 KiB flash and 4 KiB SRAM for
  `MACH_SAMD21E15`; the profile has no bootloader, so its usable application
  budget is 32,768 B.
- `test/configs/stm32f042.config:1-12` is an upstream CI configuration that
  explicitly disables nine optional symbols on top of the same pinned
  Klipper source: `WANT_SOFTWARE_I2C`, `WANT_LIS2DW`, `WANT_LDC1612`,
  `WANT_HX71X`, `WANT_CS1237`, `WANT_ADS1220`, `WANT_ADS131M0X`,
  `WANT_TRIGGER_ANALOG`, `WANT_NEOPIXEL`.

Exact commit links:

- [src/Kconfig](https://github.com/Klipper3d/klipper/blob/c9559fa04ec6b11fb1a9a1610903546319fcf310/src/Kconfig#L202-L289)
- [src/stm32/Kconfig](https://github.com/Klipper3d/klipper/blob/c9559fa04ec6b11fb1a9a1610903546319fcf310/src/stm32/Kconfig#L18)
- [src/stm32/Kconfig flash/RAM](https://github.com/Klipper3d/klipper/blob/c9559fa04ec6b11fb1a9a1610903546319fcf310/src/stm32/Kconfig#L221-L245)
- [src/stm32/Makefile](https://github.com/Klipper3d/klipper/blob/c9559fa04ec6b11fb1a9a1610903546319fcf310/src/stm32/Makefile#L21)
- [src/atsamd/Kconfig](https://github.com/Klipper3d/klipper/blob/c9559fa04ec6b11fb1a9a1610903546319fcf310/src/atsamd/Kconfig#L17)
- [src/atsamd/Makefile](https://github.com/Klipper3d/klipper/blob/c9559fa04ec6b11fb1a9a1610903546319fcf310/src/atsamd/Makefile#L10)
- [test/configs/stm32f042.config](https://github.com/Klipper3d/klipper/blob/c9559fa04ec6b11fb1a9a1610903546319fcf310/test/configs/stm32f042.config#L1-L12)

## 3. Baseline reproduction

Using the canonical full-feature all-profile configurations and the vendor
toolchain, both builds were reproduced and failed at the link stage with no
output published:

| Profile | Baseline configuration | Result | Linker overflow |
|---|---|---|---:|
| `STM32F042` | `MACH_STM32F042`, 8 KiB bootloader, USART1 250000, all optional features enabled | link failure; no ELF/bin published | **5,206 B** (`region rom overflowed`) |
| `ATSAMD_SAMD21E15` | `MACH_SAMD21E15`, no bootloader, X32K clock, USB, all optional features enabled | link failure; no ELF/bin published | **7,174 B** (`region rom overflowed`) |

The earlier Phase 2C vendor-toolchain reports recorded 5,202 B and 7,174 B;
the small F042 difference is run-to-run LTO output variance. Both baseline
rebuilds fail closed and match the historical conclusion.

## 4. Feature-reduction experiment

We applied **only** the nine upstream test-config disables above and preserved
the same pinned source/toolchain, bootloader, interface and clock choices.
The reduction keeps the core printer command surface: stepper, endstop, ADC,
SPI, I2C, hardware PWM, TMC UART, buttons, LCD, accelerometers, thermocouple,
sensor-angle, USB/serial, and the stepper edge optimization.

Valid candidate results (these are the only flashable artifacts of this
experiment, and only as offline candidates):

| Target | Flash budget | Image bytes | Flash headroom | `.text` | RAM budget | RAM used (vectors + data + bss + stack) | RAM headroom |
|---|---:|---:|---:|---:|---:|---:|---:|
| `STM32F042` minimal | 24,576 | **22,992** | **1,584** | 22,940 | 6,144 | 1,192 | 4,952 |
| `SAMD21E15` minimal | 32,768 | **24,204** | **8,564** | 24,020 | 4,096 | 1,452 | 2,644 |

Fixed stack reservation in both linker scripts is 512 B. RAM used is the sum
of `.ram_vectortable` (F042 only), `.data`, `.bss` and `.stack` from the ELF
section table. These headrooms are arithmetic static budgets; no heap-usage or
physical run-time claim is made.

Artifact identities:

- STM32F042 `klipper.bin` SHA-256
  `d66635d55e03686b6a1bcb58acb091f18ab1f308af3fcb94e7f3fc6216cb1a93`;
  `klipper.elf` SHA-256
  `5c7b8ec0b3e17d32c1b7134adf4fcd1a8642ac5be2c8466f281220e0f5d0cef4`.
- SAMD21E15 `klipper.bin` SHA-256
  `51415df8e5fc78df04c2f3e30eca5400006911abfa7c18180f7a6e013ee109af`;
  `klipper.elf` SHA-256
  `d1417b6a46cfbe7d27a5658581ef6fc71777e5cbb030f6b5cd626b7dfa32adf4`.

## 5. ELF sections, linker maps and symbol comparison

Because the baseline does not link within its real region, a **diagnostic-only**
link with an enlarged ROM region was produced from the preserved baseline
objects and the same map flags, solely to inspect sections/symbols. It is
explicitly **not flashable** and is not accepted as evidence of a valid baseline
image. The valid candidates are the minimal builds in §4.

Top normalized function-size reductions (`nm -S --size-sort`, LTO suffixes
normalized) are:

| Symbol | F042 baseline diagnostic → minimal | Δ | SAMD baseline diagnostic → minimal | Δ |
|---|---:|---:|---:|---:|
| `run_tasks` | 5,968 → 3,956 | 2,012 | 6,636 → 4,476 | 2,160 |
| `command_identify_data` | 3,893 → 3,114 | 779 | 3,783 → 3,002 | 781 |
| `command_index` | 1,872 → 1,248 | 624 | 1,888 → 1,264 | 624 |
| `i2c_dev_read` | 432 → removed | 432 | 400 → removed | 400 |
| `trigger_analog_update` | 356 → removed | 356 | 360 → removed | 360 |
| `command_neopixel_send` | 284 → removed | 284 | 240 → removed | 240 |
| `i2c_software_send_byte` | 160 → removed | 160 | 160 → removed | 160 |
| `command_query_lis2dw_status` | 152 → removed | 152 | 152 → removed | 152 |

The audit found 106 removed function symbols for F042 and 108 for SAMD21E15
(helper/inlined LTO names included), consistent with removing the optional
drivers and their dispatch/query commands. Full top-20 deltas and section
tables are in the JSON evidence. Diagnostic baseline `.text` sections were
30,956 B (F042) and 32,140 B (SAMD); the valid minimal sections were 22,940 B
and 24,020 B. Linker maps were generated in the private work root; their
SHA-256 values are recorded in the evidence.

## 6. Why these builds are not enabled for generic profiles

The reduction is the upstream **test** feature set, not a verified Creality
printer wiring profile:

- no BootGuide catalog row uses either chip;
- no stock/upstream board configuration proves required peripherals or
  bootloader geometry for a printer using F042 or SAMD21E15;
- disabling e.g. ADC or dropping boards' thermistors would be unsafe, while
  even the present nine-feature reduction removes optional sensors/NeoPixel
  behavior that a real board might need;
- the original Qt/Browser UI has no board-specific “minimal” option, and the
  Phase 3F plan expressly forbids silently converting unknown generic profiles
  to reduced-feature builds.

Therefore the default profiles remain full-featured and fail closed. If a real
board is identified later, create an explicit named board profile (wiring,
bootloader, required commands and rationale) and repeat physical validation;
do not re-label this experiment as universal support.

## 7. Side finding fixed during the audit

`mcu_builder/core.py` previously rejected an explicit `CONFIG_FOO=n` request
because Kconfig writes disabled symbols as `# CONFIG_FOO is not set`, which
the parser correctly records in `unset`, while validation only looked at the
`active` map. The auditor now treats those effective-unset entries as explicit
`n` while still rejecting symbols that Kconfig truly dropped. Without that
fix, no limited-code-size feature reduction could be requested or validated.

## 8. Limitations and gates

- No physical printer, heater, thermistor, endstop, motion or MCU flash test
  was performed for either candidate.
- No heap/stack high-water measurement exists; only static linker budgets.
- The diagnostic baseline ELF/map is oversized and non-flashable; do not copy
  it to a device.
- STM32F042/SAMD21E15 failures remain the safe default for the generic UI.
