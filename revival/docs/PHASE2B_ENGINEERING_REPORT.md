# Phase 2B Engineering Report — Original UI Firmware Builder

**Date:** 2026-12-20  
**Status:** Working local builder plus original-UI integration prototype and end-to-end lab evidence. No physical flashing, printer command, live service replacement or persistent device modification occurred.  
**Source pin:** Klipper v0.14.0, commit `c9559fa04ec6b11fb1a9a1610903546319fcf310`, archive SHA-256 `ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03`.

## 1. Summary

Phase 2B implemented the solution rather than another feasibility study:

1. **Versioned offline MCU builder** (`revival/mcu_builder/`) using the exact pinned Klipper v0.14.0 source, complete `lib/` tree, KConfig tooling, `cpp`, ARM/AVR toolchains, version metadata and strict effective-config/firmware validation.
2. **Original UI integration prototype**: the unmodified vendor frontend and `main.qml` drive the original `Other Settings → Printer Firmware Tools → Motherboard Firmware Compile → Generate → Export` workflow against the local builder through the original JSON endpoints. No replacement UI was created.
3. **End-to-end lab demonstration** for STM32F401: original UI Generate produced a validated `klipper.bin`; original Export copied it to the simulated USB directory with an identical SHA-256. The non-STM32/AVR branch also completed Generate and Export through the original remote-contract URL, redirected to the local builder.
4. **Automated validation**: 15 regression tests passed, and a full profile coverage run compiled **32 / 38** implemented profiles; the six failures are small-flash targets whose Klipper v0.14 image exceeds flash capacity. No firmware output is published on failure.
5. **Storage and packaging design**: measured lab builder/toolchain sizes and target UDISK/rootfs fit; the runtime + builder source seed still fits the 512 MiB rootfs, while embedding private ARM/AVR toolchain seeds does not.
6. **Crystal verification**: the Ender-3 S1 Plus F401 board is verified as using an **8 MHz HSE crystal**, using Creality's own F401 board variant and the official prebuilt firmware's PLL register value. Physical-flash eligibility is therefore true for that target configuration, but no physical flash was performed.

## 2. Scope and safety

- No connection to the reference device was made in Phase 2B.
- No physical MCU flashing, printer commands, live service replacement, device writes, reboot or partition changes occurred.
- The existing custom V1.11.04 and official 54.20 rootfs trees were not modified.
- The lab runs in isolated Docker containers and host/WSL disposable directories; all simulated UDISK/USB paths are workspace directories.
- The firmware builds are offline: no remote compile service was contacted. The original remote endpoint URL was resolved to the local lab builder.

## 3. Builder implementation

### 3.1 Files

| Path | Purpose |
|---|---|
| `revival/mcu_builder/core.py` | Build engine: pinned-source check, fresh UUID workspace, KConfig/Make build, effective-config validation, ELF/vector/flash validation, atomic output publish, failure handling, cancellation/timeout, disk check |
| `revival/mcu_builder/service.py` | Local HTTP service preserving original `/settings/printer/bin/` and `/api/feedback/update_klipper_bin/` contracts; async build, polling, export, no-flash guard |
| `revival/mcu_builder/profiles.py` | 38 MCU profiles across STM32, AVR, ATSAMD, ATSAM, LPC176x and RP2040 |
| `revival/mcu_builder/elfcheck.py` | Pure-Python ELF/vector-table/flash checks; no dependency on `readelf` |
| `revival/mcu_builder/source.json` | Pinned release/commit/archive hash and toolchain requirements |
| `revival/mcu_builder/sources/klipper-v0.14.0.tar.gz` | Complete pinned source including `lib/` and KConfig tooling |
| `revival/mcu_builder/Dockerfile` | Debian bookworm x86 lab image with ARM GCC, AVR GCC, `cpp`, `g++`, Python and source |
| `revival/tests/phase2b/test_builder.py` | Automated regression suite |
| `revival/tests/phase2b/build_all_profiles.py` | Build every implemented profile and emit coverage results |
| `revival/tests/phase2b/configs/` | Exact test configurations (including the exact original-UI AVR config) |

### 3.2 Pinned, complete source

- Klipper release **v0.14.0**, commit **`c9559fa04ec6b11fb1a9a1610903546319fcf310`**.
- Archive is 28,161,421 bytes with SHA-256 `ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03`.
- `source.json` records `"complete_source": true` and `"excluded_paths": []`.
- The historical `/usr/share/klipper/lib` exclusion is not used. The full source tree (about 219 MiB extracted, including `lib/`, `scripts/`, `Makefile`, `klippy/` and KConfig tooling) is available to each build.
- A build injects `klippy/.version` with `v0.14.0+c9559fa`; `out/klipper.dict` is checked to confirm embedded version metadata. Release builds must not report `?`.

### 3.3 Toolchains and separation

The lab image contains:

- `arm-none-eabi-gcc` 12.2.1 (Debian bookworm);
- `avr-gcc` 5.4.0 and `avr-libc`;
- host `cpp` and GNU Make 4.3;
- host `g++` only as the RP2040 `elf2uf2` prerequisite;
- Python 3 standard-library runtime only.

All build inputs live in the builder image and are separate from the active printing runtime. The target-device packaging design places source, toolchains, archives and workspaces under `/mnt/UDISK/sonicpad-runtime/mcu-build/`, outside the active runtime and vendor system libraries. Target device notes:

- The stock rootfs has vendor aarch64 ARM and AVR toolchains, but no host `cpp`; the builder supplies a `cpp` shim.
- The stock rootfs has no host `g++`; RP2040 target packaging needs an aarch64 host compiler or a pinned prebuilt `elf2uf2` helper (see limitations).
- No vendor system library is replaced in this phase.

### 3.4 Build correctness controls

Each build:

1. Verifies the pinned archive exists and matches its SHA-256.
2. Verifies required tools and minimum free space before starting.
3. Creates a **fresh unique workspace** (`build-<uuid>-...`) under the configured workspace root; source is extracted there.
4. Writes the requested `.config` and runs `make olddefconfig`.
5. Parses the **effective** `.config` and validates:
   - exactly one supported MCU/model;
   - exactly one bootloader offset (or AVR/ATSAM family fixed/no-bootloader case);
   - effective flash size, RAM start/size and core clock against the profile;
   - exactly one communication interface, serial baud range or CAN frequency where applicable;
   - requested active settings survived Kconfig resolution (except documented hidden/legacy derived symbols).
6. Runs `make clean` and then a new compile.
7. Validates the produced ELF and binary/hex/UF2:
   - ARM ELF32/AVR ELF machine identity;
   - `.text` and entry addresses from the selected bootloader offset;
   - vector-table SP in RAM and reset in application flash (ARM);
   - output size within flash limits.
8. Requires embedded version metadata and records SHA-256 values.
9. Publishes output only after all checks succeed, using an atomic rename into `klipper_out/<build_id>/` with `manifest.json`, `klipper.bin`/`.elf` or `.elf.hex`/`.uf2`, and `build.log`.
10. On any failure, publishes **no** output directory and retains only a failure log.

The service gives every build a unique cookie-scoped ID. The original frontend's polling contract therefore cannot return a stale binary from an earlier build. Export (`copy_printer_binary_to_disk`) accepts only a real file under the owned output root whose SHA-256 matches the success manifest, writes a temp file, verifies the copy and atomically renames it. A tampered/stale build output is refused. The legacy board-flash methods are explicitly disabled (HTTP 403) in the service prototype.

## 4. Original UI integration prototype

### 4.1 No replacement UI

The lab uses the **original vendor frontend** (`/usr/share/fluidd-pad`, including `chunk-26ea2ad3.1462fec7.js`) and the **original vendor `main.qml`**. The lab Qt shell registers the same `qtObject`/`MyClass` WebChannel contract and implements the STM32 `compileConfig` method compatibly in `tests/portable-shell/myclass.cpp`; this is a lab harness, not a replacement screen. The vendor arm64 `qt-browser` itself could not start offscreen in the lab because its Qt platform build only provides the `eglfs` plugin; this is recorded as a lab limitation, not a frontend change.

The lab nginx configuration preserves all original routes and proxies only `/settings/printer/bin/` to the local builder while leaving `/settings/*` on the lab backend. The builder preserves the original request/response shape:

```text
POST /settings/printer/bin/
{"method":"async_complie_klipper","params":{"config_text":"...","dn":"..."}}

GET /settings/printer/bin/?method=get_complie_klipper_result
{"code":"0000","data":{"status":"success","config_url":".../klipper.bin"}}

POST /settings/printer/bin/
{"method":"copy_printer_binary_to_disk","params":{"url":".../klipper.bin","u_path":"/mnt/exUDISK"}}
```

The original non-STM32 frontend path posts to
`/api/feedback/update_klipper_bin/`; the builder service accepts that path and returns `code` + `config_url`. The original frontend determines that base URL from a `get_server_url` call to `/settings/machine_info/`. The lab compatibility backend returns `http://klipper-dev.cxswyjy.com:8070`; Docker network aliases resolve that hostname to the local builder, so no external service is contacted. Production integration must override the vendor `get_server_url` value (or equivalent config) in the same way; this is a deployment step, not performed here.

### 4.2 End-to-end STM32F401 UI run

The original UI was driven through CDP in the isolated QtWebEngine lab:

1. Opened `#/FirmwareTools` and captured the default original page.
2. Selected `STMicroelectronics STM32 → STM32F401 → 64KiB bootloader → Serial (on USART1 PA10/PA9)`.
3. Clicked the original **Generate** button.
4. The original frontend called its Qt bridge (`compileConfig`), then submitted the resulting config through the original `async_complie_klipper` request.
5. The builder produced build `4e52e211c5f94db59bc3db20a9940137`; the original 30-second polling flow showed the “firmware file has been generated” dialog.
6. Clicked **Export**, chose **Export to USB flash drive**, confirmed the simulated USB location, and saw the original `/klipper.bin Export successful!` dialog.
7. SHA-256 of `klipper.bin` in the build output and in the simulated USB directory matched:
   `e81b9a4fdc78a637c7f36d8f0c7c839411a52d0f6cd11581dff24d9f11d50aa5`.

Build details: 43,812 bytes, ARM ELF entry `0x8010000`, `.text` `0x8010000`, application address `0x8010000` (64 KiB bootloader offset from `0x8000000`), vector SP `0x20010000`, vector reset `0x8016d41`, flash limit 196,608 bytes, embedded version `v0.14.0+c9559fa-...`.

Screenshots in `revival/artifacts/phase2b/screenshots/`:

- `02-firmware-tools-default.png` — original Firmware Tools page and selection menus.
- `03-firmware-tools-configured.png` — Ender-3 S1 Plus selections.
- `04-firmware-generated.png` — original “generated; is it exported?” dialog.
- `05-select-export-way.png` — original export-method page.
- `06-firmware-export-location.png` — original simulated USB location selector.
- `07-export-success.png` — original export-success dialog.

### 4.3 Non-STM32 / AVR UI run

A second clean UI run left the default `Atmega AVR / atmega2560 / UART0` selection in place and clicked the original **Generate** button:

- The frontend used its original client-side AVR config generator and its original remote-compile branch.
- The request was routed to the local builder; the builder accepted the exact generated config, including legacy derived symbols, and produced `klipper.elf.hex`.
- The original UI displayed the generated dialog and successfully exported `klipper.elf.hex` to simulated USB.
- Build `4e9b0d7f7fee4f9ba6250adb1830ffc1`: hex 125,735 bytes, SHA-256 `1bccf0950e2d5c93dec5f49278f12d0612bc0f27a5140be25edf595f339a7963`; exported SHA-256 matched.
- Evidence screenshots: `avr-firmware-tools-final.png`, `avr-firmware-generated-final.png`, `avr-export-success-final.png`.

### 4.4 Sanitized evidence

- `revival/artifacts/phase2b/ui-flow-evidence.json` — sanitized build/export/hash summary for both UI runs and test/coverage totals.
- `revival/artifacts/phase2b/builder-tests.log` — final 15-test run.
- `revival/artifacts/phase2b/coverage-all-profiles.json` — all 38 profile results.
- `revival/artifacts/phase2b/coverage-failures.txt` — linker evidence for the six flash-capacity failures.
- `revival/artifacts/phase2b/storage-measurements.json` — measured size inputs.
- `revival/tests/phase2b/configs/avr-ui-atmega2560.config` — exact frontend-generated AVR config used in validation.
- `revival/tests/phase2b/configs/stm32f401-64k-usart1.config` — Ender-3 S1 Plus config.
- No raw firmware binaries or device identifiers are published. Private build binaries/logs remain outside the public branch.

## 5. Ender-3 S1 Plus crystal and flash eligibility

**Finding:** the STM32F401 board uses an external **8.000 MHz HSE crystal**. Confidence: high.

Evidence:

1. Creality's official Ender-3S1 board variant defines `HSE_VALUE = 8000000U` for `MARLIN_CREALITY_STM32F401RC` and configures PLL from HSE:
   - [CrealityOfficial/Ender-3S1 `hal_conf_custom.h`](https://github.com/CrealityOfficial/Ender-3S1/blob/b77d06db5a57a8b7743c7ccc76bdf714e244cf6a/buildroot/share/PlatformIO/variants/MARLIN_CREALITY_STM32F401RC/hal_conf_custom.h#L91-L93)
   - [CrealityOfficial/Ender-3S1 `variant.cpp`](https://github.com/CrealityOfficial/Ender-3S1/blob/b77d06db5a57a8b7743c7ccc76bdf714e244cf6a/buildroot/share/PlatformIO/variants/MARLIN_CREALITY_STM32F401RC/variant.cpp#L136-L149)
2. The official SonicPad STM32F401 prebuilt firmware programs `RCC->PLLCFGR = 0x07412A04`, which uniquely decodes to HSE 8 MHz (PLLM=4, PLLN=168, PLLP=/4, PLLQ=7), yielding 84 MHz core and 48 MHz USB.
3. A v0.14.0 cross-build with each UI clock option produced `0x07412A04` only for 8 MHz; 12/16/25 MHz and internal-clock builds produced different PLL constants. All eight official STM32F401 images in the 54.20 firmware tree contained the same 8 MHz constant.

Consequences:

- The Ender-3 S1 Plus target settings are: STM32F401, **64 KiB bootloader**, USART1 PA10/PA9, 250,000 baud, **8 MHz HSE**.
- Physical-flash eligibility for that exact target/clock is **true**; 12/16/25 MHz/internal-clock are not physical-flash-eligible for this printer.
- Physical-flash eligibility is separate from offline build capability. **No physical flashing was performed**; actual flash/boot verification remains a later approved operation.

## 6. Tests and coverage

Command inside the final image:

```bash
docker run --rm --platform linux/amd64 \
  -v .../revival/tests/phase2b/configs:/configs:ro \
  -v .../revival/tests/phase2b/test_builder.py:/test_builder.py:ro \
  sp-mcu-builder:phase2b python3 -W ignore /test_builder.py
```

Result: **15 tests, OK**. Tests cover:

- pinned-source manifest/hash;
- STM32F401 success and validation;
- STM32F103 and STM32F407 builds;
- AVR builds including the exact UI-generated config and USB model;
- ATSAM SAM3X8E and SAME70Q20B;
- RP2040 build and UF2 output;
- LPC1768 and ATSAMD21G18;
- invalid configs (missing/unknown MCU, invalid bootloader, malformed text) rejected with no output;
- missing dependency;
- low disk space;
- deliberate compile failure;
- cancellation/interruption with no output;
- repeated and concurrent builds (unique IDs/outputs);
- async poll + export integrity + tampered-output refusal;
- failed build never returning a previous successful URL.

Full profile coverage command:

```bash
docker run --rm --platform linux/amd64 \
  -v .../revival/tests/phase2b/build_all_profiles.py:/coverage.py:ro \
  -v <output>:/out \
  -e ALL_PROFILES_OUT=/out -e ALL_PROFILES_JOBS=4 \
  sp-mcu-builder:phase2b python3 /coverage.py
```

Result: **38 profiles attempted, 32 succeeded, 6 failed**. See [MCU_BUILDER_TESTED_MATRIX.md](MCU_BUILDER_TESTED_MATRIX.md) for the complete matrix and failure reasons. The six failures are:

- STM32F042 — code exceeds 32 KiB flash;
- ATmega32U4, ATmega328P, ATmega328, ATmega168 — code exceeds their flash;
- SAMD21E15 — code exceeds 32 KiB flash.

No output directory was published for any failure.

## 7. Storage and packaging

See [MCU_BUILDER_STORAGE_BUDGET.md](MCU_BUILDER_STORAGE_BUDGET.md). Highlights:

- Lab measured raw/gzip: builder app+source 27.0/24.9 MiB; Debian ARM toolchain 800.6/185.9 MiB; Debian AVR toolchain 111.5/31.5 MiB; Debian host g++ 118.9/42.9 MiB.
- Target design uses vendor toolchains: complete Klipper v0.14 source 219 MiB raw / 16 MiB zstd; ARM 365/75 MiB; AVR 123/29 MiB. Builder extracted active environment ≈707 MiB; archives ≈120 MiB.
- UDISK: runtime (247 MiB ext4) + builder extracted (707 MiB) + archives (120 MiB) + two concurrent source workspaces (442 MiB) ≈ **1.48 GiB incremental**, fitting the 5.93 GiB UDISK with about 4.1 GiB free.
- Rootfs factory-reset seed: runtime seed + builder source seed ≈478,367,744 B, leaving ~58.5 MB (~55.8 MiB) under the 512 MiB partition limit. Adding private ARM+AVR compressed toolchains (104 MiB) would exceed the partition by ~48 MiB; reuse vendor toolchains or keep sealed archives on UDISK. RP2040's host `g++` is a further target-device packaging gap.
- Keep source/archives complete and hash-verified; never use the historical `lib` exclusion.

## 8. Remaining work / limitations

1. **Physical flash eligibility vs actual flash:** STM32F401/8 MHz is configuration-verified and flagged eligible, but no physical flash/boot test has occurred.
2. **Small-flash models:** six profiles cannot fit the pinned v0.14.0 image. Supporting them needs a different source/version or feature-limited build design, which would need explicit approval and would not be the same pinned source line.
3. **RP2040 on device:** lab validation is complete, but the device needs host `g++` or a pinned prebuilt `elf2uf2` helper.
4. **Vendor Qt bridge:** the lab uses a compatible `MyClass` implementation because vendor `qt-browser` cannot run offscreen in the lab. Production must still accept the vendor Qt `compileConfig` output; the builder's legacy/derived-key tolerance and effective-config validation were designed for that, but a direct vendor-qt-browser click test on the device was not performed.
5. **Production URL override:** `get_server_url` (or equivalent vendor config) must point the original UI's non-STM32 path at the local builder. The lab compatibility backend demonstrates the required behavior; no live service was replaced.
6. **Device install:** builder installation under UDISK, rootfs seed integration, permissions, and service wiring remain deployment work for a later approved step. No persistent device modification occurred.
7. **Prebuilt boards:** the 32 historical prebuilt firmware files were inventoried, not silently relabeled as v0.14 output. The builder's profile coverage is the current regeneration/validation path for supported models.

## 9. Reproducing the lab

1. Build the image from the `revival` directory:
   `docker build --platform linux/amd64 -f mcu_builder/Dockerfile -t sp-mcu-builder:phase2b .`
2. Run the regression suite and the all-profile coverage command as shown in section 6.
3. Start the isolated UI lab from `revival/tests/portable-shell` with `sp-ui`, the compatibility backend (`lab_backend.py`), and the builder service; the nginx include `nginx-ui-phase2b.conf` proxies `/settings/printer/bin/` to the builder, and the lab backend supplies the local `get_server_url` response.
4. Run `phase2b_ui_flow.py` (STM32) and the AVR Generate/Export sequence against the original frontend; screenshots and hashes are in `revival/artifacts/phase2b/`.
5. No step in this reproduction contacts the real SonicPad, the real printer or the remote Creality compile service.

## 10. Conclusion

Phase 2B delivers a working offline builder, an original-UI integration prototype and end-to-end evidence. The STM32F401 Ender-3 S1 Plus path generates, validates, exports and hash-verifies firmware through the original UI contract. The builder supports 38 profiles with 32 passing full-coverage builds and six explicit flash-capacity limitations. The verified 8 MHz crystal resolves the Ender-3 S1 Plus flash-eligibility question. Physical flashing, live service cutover and device installation remain deliberately out of scope and unperformed.
