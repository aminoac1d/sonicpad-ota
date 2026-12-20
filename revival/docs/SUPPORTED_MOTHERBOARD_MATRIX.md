# Supported Motherboard / MCU Matrix

**Date:** 2026-12-20  
**Basis:** original UI embedded configuration, original `mcu_params.json`, original Qt bridge/backend strings, official 54.20 and current custom V1.11.04 trees, and offline STM32F401 build tests.  
**Safety:** no physical flashing, printer commands, device writes or service changes.

## 1. What “supported” means here

The original firmware-tool UI has several layers of choices, and they do not all agree:

- the embedded frontend JSON contains **10 top-level architecture keys**;
- the initial architecture dropdown defined in the frontend has **5 options** (`AVR`, `LPC176X`, `STM32`, `GD32`, `PRU`);
- the backend `mcu_params.json` has only **2 architecture groups** (`STMicroelectronics STM32`, `Atmega AVR`) with 13 and 10 processor models;
- the Qt MyClass binary contains config templates for **STM32 and AVR**;
- the rootfs contains **ARM and AVR** cross-compilers; other families lack an obvious local compiler;
- 32 **prebuilt firmware** images cover additional known boards, including an HC32F460/Huada image that is not in the UI architecture JSON.

The table below therefore distinguishes what is **visible/configurable** from what was **verified to build**. A choice is not listed as locally verified unless it was actually built.

## 2. UI architecture and processor inventory

Source: `chunk-26ea2ad3.1462fec7.js`, embedded `58a84` JSON; initial dropdown from `firmwareObj` item `microController` (`AVR`, `LPC176X`, `STM32`, `GD32`, `PRU`).

| UI architecture key | Populated processor/model choices | Initial dropdown | Generation path observed | Local verification |
|---|---|---|---|---|
| `AVR` | 10: `atmega2560`, `atmega1280`, `at90usb1286`, `at90usb646`, `atmega32u4`, `atmega1284p`, `atmega644p`, `atmega328p`, `atmega328`, `atmega168` | Yes | Client-side config → remote service; local fallback on request exception | Not compiled in Phase 2; `avr-gcc 5.4.0` is present |
| `ATSAM` | None (`{}`) | No initial option | Not available from populated config | Not verified |
| `ATSAMD` | 7 processor models, including Arduino Zero, Adafruit Trinket M0, SAMD21E15, ItsyBitsy M4, Metro M4, SAMD51N19, Grand Central | No initial option | Non-STM32 remote path if configured | Not verified locally |
| `LPC176X` | `lpc1768`, `lpc1769` | Yes | Non-STM32 remote path; local fallback | Not verified locally |
| `STM32` | 13: `STM32F103`, `STM32F207`, `STM32F401`, `STM32F405`, `STM32F407`, `STM32F429`, `STM32F446`, `STM32F031`, `STM32F042`, `STM32F070`, `STM32F072`, `STM32H743`, `STM32H750` | Yes | Qt `compileConfig` → local `/settings/printer/bin/` build | **STM32F401 build verified** with official and v0.14.0 source (plus v0.13.0 after repairs) |
| `GD32` | `GD32F303` entry is an empty object | Yes | Non-STM32 path if a config can be generated | Not verified |
| `RP2040` | Only a `CommunicationInterface` list; no processor-model map in the embedded JSON | No initial option | Non-STM32 remote path if configured | Not verified |
| `PRU` | None (`{}`) | Yes | Non-STM32 remote path; no local PRU compiler found | Not verified |
| `LINUX` | None (`{}`) | No initial option | Non-STM32 remote path; no local host compiler found in vendor rootfs | Not verified |
| `SIMU` | None (`{}`) | No initial option | Non-STM32 remote path | Not verified |

Backend `mcu_params.json` contains only:

- **STMicroelectronics STM32**: the same 13 processor models listed above;
- **Atmega AVR**: the same 10 processor models listed above.

Thus the 10-key frontend JSON is broader than the backend `mcu_params.json`. The current frontend uses the embedded local JSON; a server-config endpoint (`/api/feedback/get_mcu_config/`) exists but was not the normal path observed. The empty families and the RP2040/GD32 entries are not evidence of offline build support.

## 3. STM32F401 — Ender-3 S1 Plus priority target

The original UI `STM32F401` JSON provides:

- `MCU=stm32f401xc`
- `CLOCK_FREQ=84000000`
- `FLASH_SIZE=0x40000`, `RAM_START=0x20000000`, `RAM_SIZE=0x10000`, `STACK_SIZE=512`
- Bootloader choices: `16KiB bootloader (HID Bootloader)`, `64KiB bootloader`, `No bootloader`
- Clock choices: `8 MHz crystal`, `12 MHz crystal`, `16 MHz crystal`, `25 MHz crystal`, `Internal clock`
- Interface choices: USB, four serial-pin options, and six CAN-pin options (USART1 PA10/PA9, USART1 PB7/PB6, USART2 PA3/PA2, USART2 PD6/PD5, plus CAN pairs)
- Default UI selection order is first option: 16 KiB HID bootloader, USB, 8 MHz. **Those defaults are not the Ender-3 S1 Plus settings.**

Authoritative/observable Ender-3 S1 Plus targets:

| Parameter | Selected value | Evidence / confidence |
|---|---|---|
| Printer model | Ender-3 S1 Plus | Official `printer-Ender3s1plus-401.cfg` header; current printer config; `printer_1.yaml` |
| MCU family/model | STM32F401 / `stm32f401xc` | Official cfg comment; live Klipper log `MCU=stm32f401xc` |
| Bootloader | **64 KiB** | Official and current printer configuration comment: “STM32F401 with ‘64KiB bootloader’”; not exposed by running MCU status |
| Interface | **Serial on USART1 PA10/PA9** | Official cfg comment; live Klipper log `RESERVE_PINS_serial=PA10,PA9` |
| Baud | **250000** | Live Klipper log `SERIAL_BAUD=250000` and printer configs |
| Core clock | **84 MHz** | Live Klipper log `CLOCK_FREQ=84000000` |
| Crystal | UI default **8 MHz**; live log confirms external crystal pins PH0/PH1 but does not state HSE frequency | **Needs board-schematic confirmation before physical flashing**; prototype used the UI default 8 MHz |
| Low-level options | Off by default; official cfg note covers optional USART2 for the 10-pin IDC path | Original UI default `lowConfigValue=false` |

This is the configuration used in the offline STM32F401 build test: STM32F401, 64 KiB bootloader, USART1 PA10/PA9, 250000 baud, 8 MHz prototype clock, low-level options off. It produced an ARM ELF with `.text`/entry at `0x8010000` and a `klipper.bin` (see the offline test report). The 8 MHz selection remains a **prototype assumption pending schematic confirmation**.

## 4. Prebuilt firmware asset inventory

`/usr/share/klipper-brain/printer_config/firmware` contains **32 files, 983,354 bytes (~0.94 MiB)** in official 54.20 and current custom V1.11.04:

| Group | Examples | Count / family |
|---|---|---:|
| STM32F401 | `klipper_401_v02.bin`, `klipper_401_64KBbootloader_CR10Smart_v02.bin`, `STM32F4_UPDATE/...`, serial variants | 8 |
| STM32F103 | `klipper_103_v02.bin`, 28 KiB/64 KiB CR10Smart variants, Ender-7 variants, serial variants | 11 |
| STM32F407 | `klipper_407_prusamini_v02.bin` | 1 |
| AVR1284P / AVR2560 / Prusa MK3S | `klipper1284P_v02.elf.hex`, `klipper2560_v02.elf.hex`, `klipper_2560_prusamk3s_v02.elf.hex`, serial variants | 5 |
| 3V3SE PA23 2304 28K | `serial/3V3SE_PA23_2304_28K.bin` | 1 |
| HC32F460 / Huada | `klipper_huada_460_v02.bin`, serial variant | 2 |
| Q5 / SR Robin Nano | `Q5-klipper/Robin_nano*.bin`, `SR-klipper/*.bin` | 4 |
| Total | | **32** |

These are **prebuilt assets**, not emitted by the Generate button. No authoritative mapping from `klipper_401_v02.bin` to Ender-3 S1 Plus was established; its exact configuration must not be assumed. Local compiled STM32F401 firmware was not byte-identical to the prebuilt file, so prebuilt images must carry explicit configuration/source manifests if they are to be used as verified recovery profiles.

## 5. Toolchain/compiler coverage

| Toolchain / family | Vendor rootfs | Notes |
|---|---|---|
| `arm-none-eabi-gcc 6.3.1` (aarch64-hosted) | Present in official 54.20; present in custom | Compiles STM32F401 and was used for official, v0.13 repaired, and v0.14.0 builds |
| `avr-gcc 5.4.0` (aarch64-hosted) | Present in official 54.20; present in custom | AVR local build not verified in Phase 2 |
| ARM CMSIS / STM32 library headers | Present as `klipper/lib` in official 54.20; **absent in custom working tree** | Required for STM32 generation |
| KConfig tooling | `library/kconfiglib` inside `klipper/lib` | Also absent in custom |
| Host `cpp` | Absent in vendor rootfs | Klipper v0.13/v0.14 Makefile uses `CPP=cpp`; `arm-none-eabi-cpp` exists; supplied via shim in prototype |
| `readelf` | Absent | Klipper `check-gcc.sh` prints a non-fatal warning; binary still builds |
| PRU / Linux / simulator toolchains | Not found in vendor rootfs | Remote compilation may handle non-STM32 paths; not verified |

## 6. Current operational status by family

- **STM32F401 / Ender-3 S1 Plus on current custom V1.11.04:** **not generated**; missing `lib` and `cpp`.
- **STM32F401 / official 54.20:** **local build succeeded** in the offline test.
- **STM32F401 / Klipper v0.14.0 prototype:** **local build succeeded** with the vendor ARM toolchain and a `cpp` shim.
- **Other populated families:** not compiled in Phase 2; the original non-STM32 remote service was not contacted. Treat their local build status as unverified.
- **Prebuilt boards:** assets present; exact mapping/config provenance is not documented in the files inspected.

## 7. Conclusion

The original UI exposes a broader architecture list than it has populated/verified local compilers for. The only architecture with a verified local build in this phase is STM32F401. The Ender-3 S1 Plus settings are **STM32F401 / 64 KiB bootloader / USART1 PA10/PA9 / 250000 baud**; 8 MHz crystal is the UI default used by the prototype but still requires board-schematic confirmation. The current custom V1.11.04 cannot perform the local STM32 build because its `lib` directory and `cpp` prerequisite are missing.
