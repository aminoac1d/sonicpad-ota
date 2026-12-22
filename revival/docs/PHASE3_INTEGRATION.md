# Phase 3A — offline release assembly and recovery

> Phase 3C supersedes the lab-only limits below with the real RC1 runtime,
  rootfs and offline SWU candidate documented in
  [PHASE3C_RC1.md](PHASE3C_RC1.md). Physical-device checks remain outstanding.

The lab tool keeps the printing runtime and matching MCU builder under one release directory. The old Creality OS, Qt shell and Python 3.7 backend remain outside the transaction. This milestone produces no flashable firmware.

## Reproduce from the repository root

Use a private Linux filesystem with Python 3.12 and a trusted checkout. The first two commands need only tracked metadata and test fixtures.

```sh
python3 revival/tools/phase3_release.py
python3 revival/tools/test_phase3_release.py -v
```

For real staging, set C3_RUNTIME to the private 77,090,213-byte gzip archive with SHA-256 `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`. Materialize the real builder files including the ARM64 helper and the 28,161,421-byte source archive under revival/mcu_builder/sources. Git LFS pointers cannot substitute for these files.

```sh
lab=$(mktemp -d)
python3 revival/tools/phase3_release.py --stage "$lab" --runtime "${C3_RUNTIME:?missing C3 archive}"
```

Inspect releases/rc1-lab/.phase3.json. Staging leaves current untouched. The release contains the C3 runtime at its root, builder/mcu_builder for Python imports from builder, and builder/bin for the private tool path. The cpp wrapper requires the vendor compiler under /usr/share/gcc-arm-none-eabi/bin. The distribution still depends on the vendor toolchains. Keep writable configs, calibration data and print jobs outside releases.

## Evidence and limits

14 tests passed on Linux with Python 3.12.16. The published pin test reads the real [fit metadata](../artifacts/phase2c/combined-rootfs/fit.json), [native pins](../tools/phase2d_native_builder/pins.json), [source metadata](../mcu_builder/source.json) and [physical build record](../artifacts/phase2d/physical-build.json). A separate checkout comparison matched 13 builder text files to their recorded digests. The private seed was unavailable here. Assembly and failure tests used miniature substitute archives. The guard checks selected paths and hashes in a trusted workspace. It does not authenticate a release or prove that the host code inside a new seed matches the MCU source.

The Python trial API requires a caller-supplied candidate health probe. Tests use callbacks and a config sentinel. A failed probe restores both prior pointers. A process exit inside the probe leaves a pending journal and blocks further trials. After interruption run the following against that lab before any service starts.

```sh
python3 revival/tools/phase3_release.py --recover "$lab"
```

Recovery restores release links only. It has no bootloader, filesystem repair, service restart or watchdog logic. Power loss and physical boot remain untested.

## Feature coverage and next work

| Area | Evidence so far | Next verification |
|---|---|---|
| Host and MCU generation | Separate 600-second host run with simulated MCU and [native F401 build](PHASE2D_NATIVE_BUILDER_REPORT.md) | Stage real seed, compare host sources, run both from the same directory under ARM64 and verify clock guard and toolchain |
| Original screen and export | Lab frontend and QML with replacement bridge, simulated USB | Vendor qt-browser Generate and Export, verify exported digest and local routing |
| Printer support | 36 of 38 emulated profiles build. STM32F042 and SAMD21E15 overflow | Keep failures explicit, audit old prebuilt profiles separately and validate S1 Plus on hardware later |
| Printing and settings | Isolated APIs and config sentinel | Validate display_status, pause_resume, virtual_sdcard, file manager, version reporting, calibration, four instances and monitoring cadence |
| Pad features | Original OS retained by design | Check keyboard, connectivity, preview, cameras, brightness, sensors, cloud and reset behavior |
| Updates | Offline release pointer recovery and earlier simulated seed regeneration | Implement procd startup recovery, bounded candidate-specific health checks, stock-service handover and failed-upgrade rehearsal |
| USB firmware | Earlier combined prototype measured 465.45 MiB of 512 MiB | Rebuild and remeasure the integrated image, check SWU offline, then separately validate physical recovery, stock USB acceptance and boot |

No device writes or hardware tests in Phase 3A. The reference pad has custom software on both slots. Stock USB acceptance cannot be inferred from that device's current state.
