# Phase 2C Engineering Report — MCU Builder Hardening and Native ARM64 Preparation

**Date:** 2026-12-20  
**Baseline reviewed:** commit `996690c8de62ce98b4a79ea6b02c35dff818bcde` (Phase 2B, accepted).  
**Status:** Offline implementation, tests, packaging prototype and physical-experiment preparation completed. **No physical device writes or execution occurred in Phase 2C.** No flashing, printer command, service replacement, reboot or persistent installation occurred.

## 1. Summary

Phase 2C hardened the accepted Phase 2B builder and prepared the first native ARM64 experiment:

1. **Build identity:** removed the global `latest_id` fallback. Every generation/poll/export resolves through an explicit session or one unambiguous legacy client scope; ambiguous, missing, expired and stale associations are rejected.
2. **Physical-flash eligibility:** replaced `flash_eligible = bool(crystal_verified)` with separate structural, effective-config, known-board-profile and actual-hardware-validation facts. Only the verified Ender-3 S1 Plus STM32F401 8 MHz board profile matches; arbitrary F401 builds are not eligible.
3. **Firmware size:** reproduced the 36,444-byte (GCC 6.3.1) and 43,812-byte (GCC 12.2.1) builds, verified identical effective configs, and identified compiler-version code generation as the complete explanation (+7,366 B `.text`).
4. **Native ARM64:** adapted the builder to the vendor ARM64 environment (private Python 3.12, vendor GCC 6.3.1/5.4.0, Python tarfile extraction, builder-owned `cpp` and `g++` shims, pinned ARM64 `elf2uf2` helper). All 38 profiles were attempted under target-equivalent ARM64: **36 pass, 2 fail** (STM32F042, SAMD21E15).
5. **Six flash failures:** under the canonical vendor toolchain the count drops from six to two; the four small AVR profiles now fit. Exact remaining overflows: 5,202 B (F042) and 7,174 B (SAMD21E15). No features were silently removed.
6. **Production integration offline:** implemented a targeted `get_server_url` routing proxy that rewrites only the MCU compile URL/port to a same-origin local builder route and passes every other response/header through. Original frontend STM32 and AVR Generate/Export flows passed; the real failure/recovery path was exercised.
7. **Packaging:** built an actual combined SquashFS prototype with the modern runtime, builder app, pinned source and selected toolchain strategy. Measured **488,062,976 B (465.45 MiB)** against the 512 MiB limit, **46.55 MiB headroom**. Verified extraction and post-UDISK-loss regeneration.
8. **Native physical experiment:** prepared host/device scripts with ownership markers, cleanup, mandatory hash verification, stock-service continuity monitoring and metrics. Offline rehearsal completed; no real device execution.

## 2. Build identity correction

`service.py` no longer has a process-global `latest_id`. Sessions are keyed by a random `session_id`, with a TTL (default 3600 s), current build and build history. Generation refuses a second concurrent build in the same session.

Association rules:

- **Explicit session cookie or `session_id`** is authoritative. A supplied `build_id` must be that session's current build.
- **Original vendor frontend compatibility:** its cross-origin XHR sends no browser credentials and its polling request has no build ID. The builder uses a strict **legacy client scope** (source address + User-Agent) only when exactly one live session exists for that scope. With zero or multiple sessions the request is rejected; there is no global fallback.
- Expired sessions are removed. Repeated generation in one session moves the current build and makes the old result/export unaddressable.
- Export validates the manifest, build directory identity, current-session ownership and SHA-256. A stale or cross-session output is refused.
- Ambiguous cookie/body values are rejected rather than resolved by preference.

Tests cover concurrent cookie sessions, repeated generation, missing cookie, expired TTL, conflicting session IDs, ambiguous legacy scope, stale build IDs and failed builds. Result: **19 builder/service tests pass**.

## 3. Board-specific physical-flash eligibility

New `mcu_builder/eligibility.py` defines the verified board profile and reports separate facts:

- `structural_binary_valid`
- `effective_config_valid`
- `known_board_profile_matched` (plus profile ID/name and mismatch details)
- `actual_hardware_validated` (always false in Phase 2C)
- `physical_flash_eligible` = structural valid and verified board profile match

The verified profile is the Ender-3 S1 Plus **CR-FDM-V24S1-301**, `stm32f401xc`, 256 KiB flash, 64 KiB RAM, 64 KiB bootloader, 8 MHz HSE, USART1 PA10/PA9 at 250000 baud, low-level options off, pinned Klipper v0.14.0 commit/archive. The automated test proves that 8 MHz alone does not qualify a build: wrong bootloader, USB interface, flash size, low-level options or source revision fail the board match.

The full matrix is in [BOARD_ELIGIBILITY_MATRIX.md](BOARD_ELIGIBILITY_MATRIX.md).

## 4. Firmware size comparison

[FIRMWARE_SIZE_COMPARISON.md](FIRMWARE_SIZE_COMPARISON.md) records the exact reproduction and comparison:

- same pinned source and byte-identical effective config;
- vendor GCC 6.3.1 build: **36,444 B**, `.text` 36,392 B, `.data` 52 B, `.bss` 512 B;
- Debian GCC 12.2.1 build: **43,812 B**, `.text` 43,758 B, `.data` 52 B, `.bss` 520 B;
- difference: **+7,366 B `.text`**, compiler-version code generation, not config/source.
- Linker maps, section tables, symbol sizes and build logs are in `revival/artifacts/phase2c/size-comparison/`.

**Canonical production toolchain:** vendor aarch64 `arm-none-eabi-gcc 6.3.1` + vendor `avr-gcc 5.4.0` with the private Python 3.12 runtime. The Phase 2B x86 Debian image remains lab-only.

## 5. Native ARM64 builder

[NATIVE_ARM64_BUILDER_REPORT.md](NATIVE_ARM64_BUILDER_REPORT.md) details the target-equivalent environment and tests. Key changes:

- Python `tarfile` extraction because vendor BusyBox tar lacks GNU `--strip-components` and no system file may be replaced;
- builder-owned `cpp` symlink to vendor `arm-none-eabi-cpp`;
- pinned static ARM64 `elf2uf2` helper (built from pinned Klipper source, SHA-256 `e19178a6…`) plus a narrow builder-owned `g++` shim for the one RP2040 rule;
- private Python 3.12.16 runtime from the modern runtime archive;
- no x86-only `readelf` dependency; pure-Python ELF validation.

ARM64 target-equivalent coverage: **38 profiles / 36 success / 2 fail / 2676.1 s**. Compared with Phase 2B x86 Debian coverage (32/38), the vendor toolchain removes four AVR failures.

## 6. Flash-capacity investigation

| Toolchain | Failed profiles | Evidence |
|---|---|---|
| Phase 2B x86 GCC 12.2.1 | 6: STM32F042, ATmega32U4, ATmega328P, ATmega328, ATmega168, SAMD21E15 | `revival/artifacts/phase2b/coverage-failures.txt` |
| Phase 2C vendor GCC 6.3.1 (ARM64) | **2:** STM32F042, SAMD21E15 | `revival/artifacts/phase2c/arm64-coverage/*.failure.log` |

Remaining overflows under the vendor toolchain:

- **STM32F042**: linker region `rom` overflowed by **5,202 bytes**. Klipper already selects `-Os` through `CONFIG_HAVE_LIMITED_CODE_SIZE` for flash < 64 KiB.
- **SAMD21E15**: linker region `rom` overflowed by **7,174 bytes**; the same limited-code-size `-Os` path applies.

Supported options investigated: the canonical Makefile already uses size-oriented `-Os` for small-flash targets, function/data sections and dead-section GC. Closing the remaining gaps would require changing the source revision, removing enabled functionality, or choosing a substantially different toolchain. These were **not** applied silently; the builder honestly rejects the two profiles and publishes no output. This does not block the Ender-3 S1 Plus implementation.

## 7. Production integration offline

### 7.1 Targeted routing

`mcu_builder/routing_proxy.py` is a reverse proxy in front of the original vendor backend:

- only JSON responses to `method=get_server_url` are modified: `klipper_complie_url` and `klipper_complie_port` are rewritten to the local same-origin builder route;
- all other paths, methods, bodies, statuses and response headers (including CORS and cookies) pass through unchanged;
- unreachable/invalid upstream responses are returned as errors, never rewritten into a false success;
- it contacts only the configured local upstream, not an external compile service.

The lab nginx config routes `/settings` through this proxy and routes `/api/feedback/update_klipper_bin/` to the local builder on the same origin as the original UI. The lab backend still returns a vendor-style remote `get_server_url` value; the proxy changes only the compile URL/port. This proves the required targeted change without touching other Creality services or the original frontend. Four proxy tests pass.

### 7.2 Original UI validation

All screenshots/log references are in `revival/artifacts/phase2c/screenshots/` and `ui-flow-evidence.json`.

- **STM32F401 end-to-end:** original frontend + original `main.qml` → original Generate → original async polling → original Export → simulated USB. Build `a25bbc96b14442e5a671025b0aca63c1`; `klipper.bin` 43,808 B; manifest/export SHA-256 `5e43b66796c854c981617d1feb5c4657b023af9b08ac756a3addce1ad5d23ac4` matched exactly.
- **AVR ATmega2560 remote-contract path:** original Generate used `http://127.0.0.1:8000/api/feedback/update_klipper_bin/` through the targeted routing; build `d01ee465a21a4639a97dc4e313e5e32c`; `klipper.elf.hex` 125,731 B; SHA-256 `225fe87d28acb0e06993ed73b613344adc1a1f95f8ed1e82e4197dabcb35f79b` matched the simulated USB export.
- **User-visible failure and recovery:** original UI selected STM32F042 (8 KiB bootloader, USB), clicked Generate, and showed the original **“Failure”** toast after **205.0 s** (within the frontend's original 30 s initial wait plus up to 30 × 6 s polling window); the builder published no output (`9864d869…` failure log). The original **Cancel** action was clicked, the Ender-3 S1 Plus STM32F401 settings were selected, and Generate succeeded in **32.3 s** (build `1e541dd0c036471eb673305b2514b9e0`, 43,812 B). This demonstrates both the original failure UX and recovery without modifying the frontend.
- No external network was used: the original remote hostname comparison was replaced by same-origin routing in the lab; the builder, proxy and lab backend were local containers. The real vendor service was never contacted.
- Lab limitation retained from Phase 2B: the vendor `qt-browser` cannot run offscreen because its Qt build only exposes `eglfs`; the lab uses the original frontend/QML with a compatible `MyClass` implementation and lab compatibility backend. The targeted proxy and UI code paths are tested, but a final vendor-qt-browser click test on the real device remains future work.

## 8. Packaging

[COMBINED_ROOTFS_FIT.md](COMBINED_ROOTFS_FIT.md) records the actual combined prototype:

- **488,062,976 B (465.45 MiB)** SquashFS, fits 512 MiB with **46.55 MiB headroom**;
- runtime archive + builder app + pinned source + builder-owned cpp/g++/ARM64 helper; vendor aarch64 ARM/AVR toolchains reused, no private toolchain copy;
- extraction verified by `unsquashfs`;
- source archive hash verified; simulated UDISK loss followed by runtime restore and F401 regeneration succeeded (`combined-arm64-f401`, 36,444 B, 251.5 s).

This is a fit/extraction/regeneration prototype, not a signed/boot-tested image and not written to a device.

## 9. Native physical experiment preparation

[NATIVE_BUILDER_TEST_PLAN.md](NATIVE_BUILDER_TEST_PLAN.md) defines the later approved experiment. Scripts are under `revival/tools/phase2c_native_builder/`:

- device runner with owned root, marker, stock snapshots, build/validate/export, resource/thermal sampling, automatic cleanup;
- ownership-checked cleanup script;
- host staging/SSH/SCP orchestrator with `--dry-run` (non-dry-run intentionally refused in this phase);
- dry-run staging plan validated; no SSH connection made.

Offline rehearsal completed in the disposable combined-rootfs chroot: build 231.9 s (first) / 213.6 s (sampled second), 36,444 B, manifest/export hash matched, ownership cleanup succeeded. The second rehearsal recorded 107 resource samples; those are host/QEMU rehearsal values, not physical device measurements. The physical device run remains unperformed.

## 10. Tests and evidence

- **19 builder/service tests pass** (`revival/artifacts/phase2c/full-tests.log`, 199.0 s): source pin, F401/F103/F407, AVR (including exact UI config and USB), ATSAM, RP2040, LPC/SAMD, invalid/missing dependency/low disk/compile failure/cancellation, concurrent/repeated builds, stale output, async export/tamper, session isolation/TTL/conflict/legacy association, board-profile eligibility.
- **4 routing proxy tests pass** (`routing-proxy-tests.log`).
- **ARM64 coverage:** 36/38 (`arm64-coverage/all-profiles.json`, failure logs).
- **x86 coverage reference:** 32/38 (`revival/artifacts/phase2b/coverage-all-profiles.json`).
- **UI evidence:** screenshots + `ui-flow-evidence.json`; failure toast at 205.0 s; recovery 32.3 s.
- **Size evidence:** maps, sections, symbols, configs, logs.
- **Rootfs evidence:** `fit.json`, extraction log, regeneration manifest/hash.
- **Native rehearsal:** `native-builder-rehearsal/`.

## 11. Remaining limitations and exclusions

1. No physical device execution, writes, flashing, printer command, service restart, reboot or persistent installation occurred.
2. Target-equivalent ARM64 testing used QEMU, not physical CPUs; native wall time/RAM/thermal behavior requires the approved experiment.
3. The vendor Qt bridge is simulated by a compatible `MyClass` because vendor `qt-browser` lacks an offscreen platform plugin; production still needs the vendor-qt on-device click test.
4. The routing proxy is lab-validated; production nginx/service wiring and the `get_server_url` upstream endpoint must be deployed in a later approved phase.
5. STM32F042 and SAMD21E15 still exceed v0.14 flash limits under the vendor toolchain.
6. The combined rootfs fits with 46.55 MiB headroom but was not built into a device image, signed or boot-tested; private toolchain copies still do not fit.
7. The compiled ARM64 `elf2uf2` helper is a host helper pinned by SHA-256; its future rebuild reproducibility is a separate packaging pin.
8. Actual hardware validation remains false for every board in Phase 2C. Only the Ender-3 S1 Plus STM32F401 8 MHz profile has structural/profile flash eligibility.

## 12. Conclusion

Phase 2C resolves the unsafe session fallback, narrows physical-flash eligibility to a verified board profile, explains the firmware size delta, adapts and verifies the builder in a target-equivalent ARM64 environment, reduces the small-flash failures to two with the canonical vendor toolchain, implements the targeted offline UI routing, measures a fitting combined rootfs, and prepares the native physical experiment. The integrated prototype is ready for review; the real device remains untouched.
