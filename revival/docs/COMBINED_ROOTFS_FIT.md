# Combined RootFS Fit — Actual Measured Prototype (Phase 2C)

**Date:** 2026-12-20  
**Scope:** Disposable combined rootfs containing the modern printing runtime, builder application, complete pinned source and the selected toolchain strategy. Built and measured with the same gzip/256 KiB SquashFS settings as the vendor rootfs. **No image was written to the device.**

## 1. Measured result

| Image | Bytes | MiB | SHA-256 |
|---|---:|---:|---|
| Official 54.20 baseline | 410,796,032 | 391.77 | `400379f0…` |
| Phase 0C-3 runtime replacement | 461,590,528 | 440.21 | `34734234…` |
| **Phase 2C combined prototype** | **488,062,976** | **465.45** | `4524eed486893cdf71499ac50267b4f47296b7f017b6a032776f6e8abb99c333` |

**Partition limit:** 536,870,912 B (512 MiB)  
**Combined result:** **fits** with **48,807,936 B (46.55 MiB) headroom**.

Measuring the real SquashFS was necessary: the Phase 2B estimate of a runtime + builder-source seed (`478,367,744 B`) used a 16 MiB zstd source estimate and did not include the actual builder helper/app. The measured combined image is 488,062,976 B with the actual 28,161,421-byte gzip source archive and 1,011,368-byte ARM64 `elf2uf2` helper. The measurement supersedes the estimate.

## 2. Contents of the combined prototype

Derived from the official rootfs extraction with:

- vendor `/usr/share/klipper`, `/usr/share/klippy-env`, `/usr/share/moonraker` and `/usr/share/moonraker-env` removed;
- modern runtime archive added at `/usr/share/sonicpad-runtime/runtime.tar.gz` (77,090,213 B, SHA-256 `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`);
- builder app/source at `/opt/sonicpad-mcu-builder/mcu_builder/`, including `klipper-v0.14.0.tar.gz` (28,161,421 B, SHA-256 `ab4d61a9…`) and `source.json`;
- builder-owned `/opt/sonicpad-mcu-builder/bin/cpp` symlink to vendor `arm-none-eabi-cpp`;
- pinned ARM64 `elf2uf2-aarch64` (1,011,368 B, SHA-256 `e19178a6…`) and `g++` shim;
- vendor aarch64 `arm-none-eabi-gcc` 6.3.1 and `avr-gcc` 5.4.0 reused in place, with no private toolchain copy.

This is the selected toolchain strategy: the vendor toolchains remain immutable system prerequisites in the rootfs; the builder adds only ownership-contained shims/helpers. The modern runtime archive is generated at first boot to `/mnt/UDISK` by the existing seed/runtime mechanism; the builder source is extracted per build by Python `tarfile` (no GNU tar dependency).

## 3. Extraction and source-completeness verification

- `unsquashfs` extraction of `combined.sqsh` succeeded.
- Extracted source archive SHA-256 matched the pinned `ab4d61a9…` exactly.
- Extracted runtime archive SHA-256 matched `b2798837…`.
- Builder helper hash matched the pinned ARM64 helper; vendor toolchains were present.
- A simulated UDISK loss removed all `/mnt/UDISK` contents. The runtime was restored from the rootfs seed (`/usr/share/sonicpad-runtime/runtime.tar.gz`), then the builder regenerated an STM32F401 firmware from the rootfs-pinned source archive using the private Python 3.12 runtime on UDISK and the vendor ARM toolchain.
- The builder's extracted source had **2,518 files**, with `lib/`, `scripts/` and `klippy/` present and `klippy/.version = v0.14.0+c9559fa`.

### Post-UDISK-loss regeneration result

| Field | Value |
|---|---|
| Build ID | `combined-arm64-f401` |
| Build time | 251.5 s (QEMU target-equivalent ARM64) |
| Output | `klipper.bin` 36,444 B |
| SHA-256 | `cac34d78c16d176ad6379cfd99053a1b1b098f4b0b14e9e3a04937444b8687a7` |
| ELF entry / `.text` | `0x8010000` / `0x8010000` |
| Flash limit | 196,608 B |
| Vector SP / reset | `0x20010000` / `0x801266d` |
| Toolchain | vendor aarch64 `arm-none-eabi-gcc` 6.3.1 |
| Board match | Ender-3 S1 Plus profile matched; actual hardware validation still false |

The exported/test output was not copied to a real USB device; validation was manifest/hash based in the disposable rootfs.

## 4. Implications

- The combined **rootfs seed fits** the 512 MiB partition with ~46.5 MiB headroom when it carries the runtime archive, builder app and complete source archive, and reuses the vendor toolchains.
- Embedding a private copy of the ARM and AVR toolchains still does **not** fit; the Phase 2B measurement of that option remains valid. Toolchain reuse is therefore part of the production design, with version pinning and verification.
- The RP2040 requirement is solved without a host `g++` in the rootfs: a static ARM64 `elf2uf2` helper plus a narrow builder-owned `g++` shim is included (~1 MB).
- The runtime archive and builder source archive are already compressed inside the gzip SquashFS; no extra unpacked tree is included in the rootfs seed.
- This is a fit/extraction/regeneration prototype, not a signed or boot-tested firmware image. No partition was written and no device was modified.

## 5. Evidence

Under `revival/artifacts/phase2c/combined-rootfs/`:

- `fit.json` — measured sizes, hashes, headroom and contents.
- `unsquashfs.log` — extraction check.
- `combined-regeneration.log` — simulated UDISK-loss restore and regeneration.
- `combined-regeneration-manifest.json` — validated build manifest.
- `combined-regeneration.sha256` — firmware output and manifest hashes (binary not published in the branch).
