# Phase 2D — Native SonicPad MCU Builder Corrections and Conditional Physical Validation

**Date:** 2026-12-21  
**Base:** Phase 2C commit `0e6d1ff90f4d117b0931d7ec9f8125adb5f6d9fa` (`phase0c3-hardening`)  
**Result:** Offline rehearsal **12/12 passed**; exactly **one** temporary native STM32F401 build completed on the owner-approved Ender-3 S1 Plus device and was removed afterwards. No MCU connection, flashing, G-code, external USB export, service cutover, bootloader/firmware update or persistent installation occurred.

## 1. Scope and safety boundaries

Phase 2D corrected the native MCU build staging path so that it no longer assumes a persistent `/mnt/UDISK/sonicpad-runtime` runtime. It stages the exact verified C3 runtime and Phase 2C builder in one token-derived, owned temporary directory, monitors safety continuously, cleans up in all exit paths, and verifies device/config continuity.

The physical phase was conditional on all mandatory offline scenarios passing. They did. The physical run used the same final host orchestrator and device scripts that passed the offline rehearsal.

## 2. Pinned inputs

| Input | Pin / observation |
|---|---|
| Klipper source | v0.14.0, commit `c9559fa04ec6b11fb1a9a1610903546319fcf310`; archive 28,161,421 B, SHA-256 `ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03` |
| C3 runtime archive | 77,090,213 B, SHA-256 `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11` |
| Private runtime Python | 3.12.16 binary, 45,841,129 B, SHA-256 `3f586c9162b48998394204cd1f95c5fcdcedc5aa0a250130691779804a39d202`; extracted inside the temporary owned root and used from there |
| Builder | Phase 2C `mcu_builder/` package plus pinned ARM64 `elf2uf2` helper and `g++` wrapper; all 24 staged files pinned in `pins.json` |
| Target config | `stm32f401-64k-usart1.config`, SHA-256 `94e4351920a443dfb4809cd0f43d8874f6a45536a4ed2ad2fdc1de57c20c6379` |
| Toolchain observed on device | `arm-none-eabi-gcc 6.3.1`, `avr-gcc 5.4.0`, `GNU Make 4.3` |
| Update safety check | Reviewed Phase 0C-5 script, with one self-process skip correction so its own explicit watcher argument is not classified as an updater; hash pinned in `pins.json` |

## 3. Corrections implemented

### 3.1 Self-contained temporary runtime

- The orchestrator builds a single bundle containing the pinned runtime archive, builder, source archive, configs, helper binaries and scripts.
- The manifest pins every staged file and the runtime Python binary. All uploads are SHA-256 verified on the device before bootstrap.
- Bootstrap verifies the marker, manifest and bundle hashes, extracts the bundle, extracts the runtime under the same owned root, and verifies the private Python hash before starting the worker.
- The worker is launched with the private Python from the temporary root, with `toolchain_paths` pointing at the staged helper directory. It never falls back to `/mnt/UDISK/sonicpad-runtime`.

### 3.2 Ownership, cleanup and recovery

- One canonical token-derived path: `/mnt/UDISK/sonicpad-phase2d-<token>`; unexpected parent paths, existing paths, symlinks and mismatched markers are refused.
- Marker fields include magic, schema, canonical path, token, creator, state and timestamps; cleanup validates the marker and canonical path before deleting.
- Cleanup is finally-based and covers startup failures, ordinary exceptions, size/compile failures, `SystemExit`, signal termination and interrupted builds.
- Worker termination is bounded (SIGTERM then SIGKILL to the owned process group) and the bootstrap owner confirms no owned processes remain before root deletion.
- SSH-disconnect recovery was hardened so a concurrent recovery cleanup is not treated as an owned target, and the host accepts a root that disappeared because the original bootstrap finished its own finally cleanup. Recovery waits briefly for that handoff and only then escalates.
- Process ownership is constrained to processes sharing the current root filesystem, and cleanup processes are exempt from being treated as targets.

### 3.3 Continuous safety monitor

The monitor reuses the reviewed Phase 0C-5 checks and samples on a monotonic schedule:

- stock process identity/start-time continuity (4 Moonraker instances, 1 Klippy, 1 MCU);
- stock HTTP health on ports 7125–7128 and stock `/tmp/klippy_uds*` sockets;
- active firmware-update detection, allowing only the verified passive vendor `swupdate-progress -w` watcher;
- printer idle state (standby) and stock HTTP state stability;
- memory availability, memory PSI, disk free space, owned-root growth and thermal readings against readable trip points;
- device responsiveness and unexpected new physical hardware access relative to the captured stock baseline.

The monitor records an abort reason on unsafe resources, stock changes, lost monitoring or a missed schedule deadline. Only one build worker is used (`jobs=1`).

### 3.4 Host orchestrator

- Dry-run is the default; execution requires `--execute` plus `--confirm-execute <token>`.
- SSH host identity is verified: OpenSSH host-key fingerprint/known-hosts path, or PuTTY `-hostkey`.
- Every transferred artifact is hash-verified; original stock config hashes are collected before and after; the owned root is removed and absence verified.
- `--recover-only` provides a safe recovery path after an interrupted or disconnected run.

## 4. Offline rehearsal

The rehearsal ran the **exact final host orchestrator** against an isolated ARM64 vendor rootfs chroot under QEMU. The environment used the real C3 runtime archive, the real Phase 2C builder and pinned Klipper source, vendor BusyBox 1.27.2 and Dropbear 2015.71, plus mock stock Moonraker/Klipper/UDS/HTTP services and test-only thermal, memory, firmware-environment and process fixtures. The real device was not contacted by the rehearsal.

| Scenario | Result | Time (s) | Expected safe outcome |
|---|---:|---:|---|
| `success` | PASS | 496.4 | STM32F401 build/export succeeded; root removed; no owned processes |
| `missing-runtime` | PASS | 50.9 | Manifest missing `runtime.tar.gz`; bootstrap refused and cleaned |
| `invalid-hashes` | PASS | 52.3 | Bundle SHA-256 mismatch refused |
| `compile-failure` | PASS | 402.5 | Deliberate STM32F042 build failure handled as a safe failed build |
| `memory-threshold` | PASS | 55.9 | `MemAvailable 102400 kB` below baseline threshold |
| `thermal-threshold` | PASS | 51.8 | 85.0 °C above 80.0 °C test limit |
| `active-firmware-update` | PASS | 52.9 | Pending update state detected before build |
| `stock-loss` | PASS | 200.4 | Stock process/port loss detected and build aborted |
| `ssh-disconnect` | PASS | 205.4 | Host transport dropped; recovery/original finally removed root; no owned processes |
| `interrupt-build` | PASS | 203.1 | Signal 15 interrupted the build; cleanup completed |
| `existing-dir` | PASS | 25.8 | Pre-existing directory refused and preserved |
| `ownership-mismatch` | PASS | 4.4 | Wrong-token marker refused cleanup; fixture preserved then test-cleaned |

Two external sentinel files (one under UDISK, one under `/tmp`) were unchanged across all scenarios. No temporary owned root or owned process remained. The successful rehearsal produced the same 36,444 B STM32F401 binary size as the final target build; its effective config and ELF validation match the physical result (Section 5.4).

Sanitized evidence: [offline-rehearsal-summary.json](../artifacts/phase2d/offline-rehearsal-summary.json) and [offline-success-build.json](../artifacts/phase2d/offline-success-build.json).

## 5. Physical experiment

### 5.1 Preflight

Read-only preflight and the bootstrap baseline confirmed:

- four Moonraker services, one Klippy service and one `klipper_mcu` process; stock ports 7125, 7126, 7127 and 7128 listening; `/tmp/klippy_uds` present;
- stock HTTP baseline accepted: port 7125 connected with `klippy_state="error"` and `print_stats.state="standby"`, ports 7126–7128 disconnected (the same pre-existing baseline shape as Phase 0C-5), not printing;
- three readable thermal zones; lowest trip point **95.0 °C**; initial readings ~36.5–38.6 °C;
- no persistent `/mnt/UDISK/sonicpad-runtime` and no `/opt/sonicpad-mcu-builder`; no existing owned root;
- update check `SAFE` with only the verified passive vendor watcher present.

### 5.2 One native build

| Measurement | Value |
|---|---:|
| Build wall time | **65.959 s** |
| Compiler descendant CPU | 42.832 s user + 5.504 s system (48.336 s CPU) |
| Peak compiler-descendant RSS | 35,752 KiB (~34.9 MiB) |
| Worker peak RSS | 26,364 KiB (~25.7 MiB) |
| Monitor samples / max schedule delay | 24 / 4.076 s (5 s interval) |
| Peak memory used (MemTotal − available) | 685,676 KiB (~670 MiB) |
| Minimum available memory | 1,345,044 KiB (~1.28 GiB) |
| Minimum UDISK free | 5,235,924 KiB (~4.99 GiB) |
| Maximum owned-root growth | 573,547 KiB (~560 MiB) |
| Maximum thermal reading | **43.175 °C** (limit 95.0 °C) |
| Monitor failures | none |

The build used the required Ender-3 S1 Plus profile: STM32F401xC, 64 KiB bootloader, 8 MHz HSE, USART1 PA10/PA9, 250000 baud, Klipper v0.14.0 (`c9559fa`), vendor ARM GCC 6.3.1. The manifest reports the expected effective config, entry `0x8010000`, flash limit `196608` B, text at `0x8010000` size `36392` B, reset `0x801266d` and SP `0x20010000`.

| Output | Bytes | SHA-256 |
|---|---:|---|
| `klipper.bin` | 36,444 | `39a7fd951c01cf94baaa28529dc0749472b02ac6b67eea6e6e3555d886369d10` |
| `klipper.elf` | 474,132 | `a447933c3709d2774ccdd8259a510dd33d2fe1ce4b522a0d771c73ce0d915862` |

The export was written only to the owned root's simulated test/export directory; no external USB filesystem was used. The worker result records `physical_flash_performed=false`, `printer_commands_sent=false`, `real_usb_exported=false`.

### 5.3 Cleanup and continuity

- Owned root removed; `root_absent=true`; no owned processes remained.
- Config hashes before/after were unchanged.
- Stock service continuity was confirmed by the monitor and a read-only post-run check: the same four Moonraker PIDs, Klippy PID and MCU PIDs remained, ports 7125–7128 stayed listening, and `/tmp/klippy_uds` remained present.
- No persistent runtime, builder, test fixture directory or downloadable firmware remains on the device.

### 5.4 Comparison with the ARM64 rehearsal

| Check | Rehearsal | Physical | Finding |
|---|---|---|---|
| Effective `.config` SHA-256 | `8083551087b35f5bc31103c038ecba0efd8333af4226c184bb3ac9d9fbae8416` | same | Identical |
| Requested config SHA-256 | `94e4351920a443dfb4809cd0f43d8874f6a45536a4ed2ad2fdc1de57c20c6379` | same | Identical |
| ELF validation | same entry/text/vector/flash fields | same | Identical |
| Firmware size | 36,444 B | 36,444 B | Identical |
| Binary SHA-256 | `78e5582cbcb22fc18e452ed1a75f7b1574ab955b9196c7727e44190066d7198b` | `39a7fd95…` | Different; investigated below |
| ELF SHA-256 / size | `1486a5ba…` / 474,144 B | `a447933c…` / 474,132 B | 12-byte size difference; investigated below |
| `.text` layout | `0x8010000`, `0x8e28` B | same | Identical |
| `.data` layout | `0x20000000`, `0x34` B | same | Identical |

**Difference investigation:** Klipper embeds its wire-protocol identify dictionary in `command_identify_data` as zlib-compressed JSON. 23 of 36,444 binary bytes differ; all differing regions fall inside the `command_identify` code/data regions and the compressed identify block. The decoded dictionaries are **identical except for the `version` field** (no differing dictionary keys; both 12,922 uncompressed bytes), while the compressed block changes from 4,170 to 4,171 bytes because the build timestamp/build-host suffix differs. The comparison tool found **zero unexplained differing regions** (`differences_explained_by_identify_version=true`). The 12-byte ELF size difference matches `.debug_str` (28,318 → 28,306 B), attributable to the different temporary build workspace path and build-host metadata; functional `.text` and `.data` addresses and sizes are identical. Both manifests report the requested source/version and `verified=true`; the embedded timestamp/build-host string necessarily differs, and the physical hostname is redacted from public evidence. The conclusion is **equivalent effective configuration, toolchain, ELF structure and firmware size**, with the hash difference explained by build metadata rather than a configuration or code change.

Sanitized evidence: [physical-build.json](../artifacts/phase2d/physical-build.json) and [build-comparison.json](../artifacts/phase2d/build-comparison.json). The host-only comparison helper is [compare_builds.py](../tools/phase2d_native_builder/compare_builds.py); it decodes the identify dictionary without executing either image and reports unexplained differing regions.

## 6. Stop conditions honored

- No physical MCU connection or flashing.
- No G-code, printer command or motion request.
- No external USB export.
- No touchscreen/nginx modification.
- No firmware update, bootloader change, service cutover or persistent installation.
- No automatic progression to a later phase.

## 7. Conclusion

Phase 2D is complete and accepted: all mandatory offline scenarios passed with external sentinels unchanged, and the single authorized native STM32F401 build succeeded, exported only to the owned temporary directory, was removed, and left stock services/configuration continuous. The physical output matches the rehearsed build in effective configuration, ELF structure and size; remaining binary differences are build metadata.

The full implementation, tests, and sanitized evidence are committed on
`phase2d/native-builder-corrections` (implementation/evidence commit `dfa1509`;
this report correction is a follow-up documentation commit on the same branch).
The final GitHub commit hash is reported with the handoff.
