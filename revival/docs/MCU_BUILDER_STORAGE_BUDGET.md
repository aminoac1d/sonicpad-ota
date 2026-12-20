# MCU Builder Storage Budget and Packaging Design

**Date:** 2026-12-20  
**Scope:** measured Phase 2B lab builder plus target-device design for SonicPad UDISK (5.93 GiB) and the 512 MiB rootfs (`/rom`). No files were installed on the device.

## 1. Measured lab builder (`sp-mcu-builder:phase2b`)

Measured from the isolated Debian x86_64 builder image. Sizes are bytes; MiB are base-2.

| Component | Extracted/raw | gzip (measured in container) |
|---|---:|---:|
| Builder app (`/opt/sonicpad-mcu-builder`, includes pinned source archive) | 28,331,746 B (27.0 MiB) | 26,092,265 B (24.9 MiB) |
| Debian ARM toolchain (`arm-none-eabi-*`, GCC 12.2.1) | 839,440,917 B (800.6 MiB) | 194,948,902 B (185.9 MiB) |
| Debian AVR toolchain (`avr-*`, GCC 5.4.0) | 116,893,974 B (111.5 MiB) | 33,056,590 B (31.5 MiB) |
| Debian host `g++`/runtime deps | 124,694,755 B (118.9 MiB) | 45,001,748 B (42.9 MiB) |
| Prebuilt known-board firmware files (32 files) | 983,354 B (0.94 MiB) | — |

The Docker toolchain split is larger than the vendor aarch64 toolchains already present in the SonicPad rootfs, because Debian splits `gcc` and newlib libraries across separate directories. The lab image is for functional validation; the target package should use pinned copies of the smaller vendor toolchains (or an explicitly sealed private copy), not the Debian directory layout.

## 2. Target-device builder design

Recommended layout on `/mnt/UDISK` (outside the active printing runtime):

```text
/mnt/UDISK/sonicpad-runtime/mcu-build/
  releases/
    klipper-v0.14.0-c9559fa/
      source/                 # complete Klipper source, including lib/
      source.json             # source/commit/archive hash and toolchain pins
      version
  toolchains/
    arm-none-eabi-<version>/
    avr-gcc-<version>/
  archives/
    klipper-v0.14.0.tar.gz    # or .tar.zst; hash from source.json
    arm-toolchain.tar.zst
    avr-toolchain.tar.zst
  workspaces/                 # fresh UUID workspace per build; disposable
  logs/                       # failure logs retained for diagnostics only
```

- Build workspaces are created under UDISK, not `/tmp` (the device `/tmp` tmpfs is too small for a full source extraction).
- Source and toolchains are read-only for the build user. Only the per-build workspace and the unique output directory are writable.
- Every successful output directory is `klipper_out/<build_id>/` with `manifest.json`, validation data, source/toolchain hashes and artifact SHA-256 values. A failed build publishes no output directory.
- The pinned source must be complete; the legacy `klipper/lib` exclusion is forbidden.

### Target component sizes

Measured in Phase 2 from the vendor aarch64 trees and pinned source (zstd-3):

| Asset | Extracted | Compressed (zstd-3) |
|---|---:|---:|
| Klipper v0.14.0 complete source (incl. `lib`) | 219 MiB | 16 MiB |
| Vendor `gcc-arm-none-eabi` | 365 MiB | 75 MiB |
| Vendor `avr-gcc` | 123 MiB | 29 MiB |
| Official Klipper 0.11 `lib` (for comparison) | 170 MiB | 9.4 MiB |
| Prebuilt known-board files (32) | 0.94 MiB | — |

The lab measured gzip rather than zstd for its Debian toolchains; the target numbers in the table above retain the Phase 2 zstd measurements for the vendor trees.

## 3. Combined fit on UDISK

Observed device capacity/free space (Phase 1/0C5): UDISK is 5,993,772 KiB (5.72 GiB), with about 5,940,368 KiB (5.67 GiB) free.

| Item | Footprint | Notes |
|---|---:|---|
| Existing modern runtime extraction | ~247 MiB on ext4 (226 MiB apparent) | Phase 0C-2/0C-3 measurement; separate from builder |
| Builder installed extracted environment | ~707 MiB | 219 MiB source + 365 MiB ARM + 123 MiB AVR |
| Builder compressed archives retained | ~120 MiB | 16 + 75 + 29 MiB zstd |
| One active build workspace | ~219 MiB + small output | Source copy; toolchains shared read-only |
| Two concurrent builds | ~442 MiB | source copies + <=2 MiB outputs |
| Prebuilt known-board profiles | 0.94 MiB | optional recovery assets |
| **Total with two concurrent builds** | **~1.48 GiB incremental (~1.52 GiB including ~35 MiB existing UDISK use)** | 247 + 707 + 120 + 442 + 1 MiB |

This fits the device with roughly **4.1 GiB free**. Even if the compressed archives are kept alongside the extracted environment, there is substantial headroom. Toolchains must be shared read-only rather than copied into every workspace; the current `core.py` extracts only the source into each workspace and uses shared `PATH` toolchains.

## 4. Combined fit in the 512 MiB rootfs / factory-reset seed

Reference measurement from Phase 0C-3:

| Image/seed | Measured size | Headroom to 536,870,912 B |
|---|---:|---:|
| Official 54.20 baseline rootfs | 410,789,300 B (391.76 MiB) | 126,081,612 B (~120.2 MiB) |
| Replacement clone: vendor Klipper/Moonraker removed + C3 runtime archive | 461,590,528 B (440.21 MiB) | 75,280,384 B (~71.8 MiB) |
| + compressed Klipper v0.14.0 source seed (16 MiB) | 478,367,744 B | 58,503,168 B (~55.8 MiB) |
| + private compressed ARM+AVR toolchains (75 + 29 = 104 MiB) | 587,419,648 B | **over by 50,548,736 B (~48.2 MiB)** |

**Conclusion for the factory-reset seed:**

- A seed containing the runtime archive and the complete Klipper v0.14.0 source (but no private toolchain copies) still fits the 512 MiB rootfs, with about **56 MiB headroom**.
- A seed containing private copies of both ARM and AVR toolchains as well does **not** fit without removing more vendor content or adding another storage source.
- Recommended recovery strategy: embed the runtime + builder source in `/rom`; reuse the vendor ARM/AVR toolchains already present in `/rom` as immutable system build prerequisites (the builder does not modify them), or keep their sealed archives on UDISK if a completely self-contained private toolchain copy is required.
- **RP2040:** the vendor rootfs has no host `g++`, which Klipper uses to build `elf2uf2`. The lab x86 image includes host `g++`. A target-device package needs an aarch64 host C++ toolchain or a pinned prebuilt `elf2uf2` helper; the Debian lab g++/runtime dependency measured 118.9 MiB raw / 42.9 MiB gzip. RP2040 must not be claimed as target-device-ready until that prerequisite is packaged.

## 5. Packaging recommendations

1. Store compressed, hash-verified source/toolchain archives and extract a disposable workspace on demand; never run `mksquashfs` or tarball packaging with `lib/` excluded.
2. Use a source manifest (`source.json`, already included in this installment) with release, commit, archive SHA-256, archive bytes, version string and toolchain pinning.
3. Share toolchains read-only across concurrent builds; isolate only source/workspace/output per build.
4. Use per-build UUID output directories and a manifest; retain the last few outputs and failure logs only, with explicit cleanup.
5. Keep build outputs under an owned directory and verify export copies against the manifest hash before exposing them to the original USB export path.
6. Keep factory-reset seeds separate from active UDISK extraction. Do not rely on UDISK surviving a factory reset.
7. Do not ship historical prebuilt binaries as if they were generated from v0.14; either regenerate them with the pinned builder or label them as historical assets with source/version constraints.

## 6. Current status

The lab builder and the 14/15-test suite fit entirely in the isolated x86 image; no target-device install, rootfs seed build, physical flash or device write occurred. The UDISK capacity and rootfs headroom figures are measurements, not a claim that a new firmware image has been built, signed or boot-tested.
