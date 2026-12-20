# Firmware Size Comparison — 36,444 vs 43,812 bytes

**Date:** 2026-12-20  
**Target:** Ender-3 S1 Plus, STM32F401 (`stm32f401xc`), 64 KiB bootloader, USART1 PA10/PA9, 250000 baud, 8 MHz HSE, Klipper v0.14.0 commit `c9559fa04ec6b11fb1a9a1610903546319fcf310`.

## Result

Both builds used the **same pinned Klipper v0.14.0 source and the same effective `.config`** (verified byte-for-byte equal in `vendor-effective.config` and `x86-effective.config`). The size difference is compiler-version code generation, not configuration, source revision, or enabled features.

| Build | Toolchain | `klipper.bin` | `.text` | `.data` | `.bss` | `.stack` |
|---|---|---:|---:|---:|---:|---:|
| Phase 2 prototype | Vendor aarch64 `arm-none-eabi-gcc` 6.3.1 (20170620) | **36,444 B** | 36,392 B | 52 B | 512 B | 512 B |
| Phase 2B lab/UI | Debian x86_64 `arm-none-eabi-gcc` 12.2.1 (20221205) | **43,812 B** | 43,758 B | 52 B | 520 B | 512 B |
| Difference | GCC 12.2.1 minus GNU Tools 6.3.1 | **+7,368 B** | **+7,366 B** | 0 | +8 B | 0 |

- The 36,444-byte binary's `.text` + `.data` equals its raw binary size (36,392 + 52); the 43,812-byte binary has the same relation with a small alignment tail (43,758 + 52 = 43,810, plus 2 bytes of segment alignment).
- The historical hashes recorded in Phase 2 (`23c75bec…`) and Phase 2B (`e81b9a4f…`) were not bit-identical to today's rebuilds because the embedded Klipper version string contains the build timestamp (and host name). Today's rebuilds reproduced the **exact sizes** (36,444 and 43,812) but not the historical hashes: vendor rebuild `d8b38768…`, Debian rebuild `235fbebf…`. Bitwise reproducibility therefore requires pinning the embedded version timestamp/hostname and the exact toolchain/build environment; per-build manifests must always record the actual hash.
- A separate ARM64 vendor-toolchain build through the Phase 2C builder produced 36,440 bytes while the combined-rootfs build produced 36,444 bytes with the same toolchain and config. This small (~4 B) variation is consistent with non-deterministic LTO/object ordering or build-path/timestamp metadata; it reinforces “pin the environment and record every hash” rather than assuming a single fixed byte count.

## Compiler, flags and sections

- Klipper v0.14.0 uses `-O2` by default, `-ffunction-sections -fdata-sections`, `-flto=auto -fwhole-program`, and `-Wl,--gc-sections`. `CONFIG_HAVE_LIMITED_CODE_SIZE` adds `-Os`; it is set automatically for small-flash targets (`FLASH_SIZE < 0x10000`) and is not set for the 256 KiB STM32F401.
- Verification of compiler versions from the build logs/manifests:
  - vendor: `arm-none-eabi-gcc (GNU Tools for ARM Embedded Processors 6-2022-q4-major) 6.3.1 20170620 (release) [ARM/embedded-6-branch revision 249437]`
  - Debian: `arm-none-eabi-gcc (15:12.2.rel1-1) 12.2.1 20221205`
- Enabled feature symbols were identical in both effective configs (all `CONFIG_WANT_*`, `CONFIG_HAVE_*`, USB serial identity, `CONFIG_INLINE_STEPPER_HACK`, STM32F4/DFU options, etc.).
- The `.text` growth is spread across generated code: LTO symbol names differ between GCC generations, so a naive symbol-name diff shows many “new” symbols. The total section deltas and the matching config/source pin are the authoritative comparison. Linker maps and per-symbol size lists from both builds are included in `revival/artifacts/phase2c/size-comparison/`.
- The Phase 2B binary was built by the Debian lab image. The Phase 2 binary was built by the vendor aarch64 toolchain in a disposable vendor rootfs. No source/config change was made to produce the size change.

## Canonical production toolchain

**Recommendation:** use the SonicPad's existing vendor aarch64 toolchain (`arm-none-eabi-gcc 6.3.1` and `avr-gcc 5.4.0`) with the private Python 3.12 runtime, the complete pinned Klipper source, and the builder-owned `cpp` shim. This is the toolchain that reproduced the smaller historical 36,444-byte image and, in the Phase 2C ARM64 coverage run, reduced the flash failures from six to two (see `BOARD_ELIGIBILITY_MATRIX.md`).

Do not treat the Debian GCC 12.2.1 numbers as target production sizes; they are lab-only. A future update that changes the vendor toolchain must re-run the full coverage matrix and record new manifests.

## Evidence (sanitized)

Under `revival/artifacts/phase2c/size-comparison/`:

- `vendor-build.log`, `x86-build.log` — toolchain/compile/link evidence (host name sanitized).
- `vendor-sections.txt`, `x86-sections.txt` — `readelf -S`.
- `vendor-size-A.txt`, `x86-size-A.txt` — `arm-none-eabi-size -A`.
- `vendor-symbols.txt`, `x86-symbols.txt` — `arm-none-eabi-nm -S --size-sort`.
- `vendor-klipper.map`, `x86-klipper.map` — linker maps (map emission added only to disposable source copies).
- `vendor-effective.config`, `x86-effective.config` — byte-identical effective configs.
- `section-symbol-diff.json` — machine-readable section/symbol deltas.
- `vendor-summary.txt`, `x86-summary.txt` — binary size/hash summary.

No firmware binary is published in the branch.
