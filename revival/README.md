# SonicPad Revival — preservation, recovery and MCU-builder engineering

This branch (`phase0c3-hardening`) preserves the sanitized reproducible work for
**Candidate A**: the original Creality SonicPad OS, kernel, vendor UI and
hardware services, plus an independent modern CPython printing runtime.
Phase 0C-5 completed one isolated physical runtime validation. Phase 1 added
complete read-only device preservation, encrypted backup verification, official
recovery-resource verification and recovery/integration planning. Phase 2
audited the original printer-firmware generation feature and prototyped an
offline Klipper v0.14.0 MCU builder. Phase 2B implemented that builder, integrated
it with the original UI in an isolated lab, and validated Generate/Export for
STM32F401 and AVR. Phase 2C hardened build identity, board eligibility and
target-equivalent ARM64 support, built a measured combined rootfs prototype,
and prepared (but did not execute) the first native ARM64 experiment.
The work is **not** a firmware release: no firmware deployment, restore,
flashing, service cutover or persistent installation occurred.

## Phase 3F (current offline candidate)

Phase 3F resumes from RC3 and produces an offline **RC4** candidate. It
restores the BootGuide workflow with generated pinned-Klipper v0.14.0 assets
for 37/40 card models and 10/10 line-write models, explicitly blocks the three
unsupported/ambiguous rows, guards `/files` copies with actual-byte
verification and verifies direct-flash asset identity before forwarding to the
vendor implementation. It also audits the two non-BootGuide small-flash
profiles (STM32F042 and SAMD21E15) and keeps their generic defaults
fail-closed. No physical device, USB, printer, MCU or bootloader was touched.

- [Phase 3F RC4 report](docs/PHASE3F_RC4.md)
- [Phase 3F BootGuide 50-model matrix](docs/PHASE3F_BOOTGUIDE_MATRIX.md)
- [Phase 3F MCU optimization report](docs/PHASE3F_MCU_OPTIMIZATION.md)
- [Phase 3F physical acceptance and recovery](docs/PHASE3F_ACCEPTANCE_RECOVERY.md)
- [Phase 3E RC3 report](docs/PHASE3E_RC3.md)

## Phase 3E (previous offline candidate)

Phase 3E resumes from RC2 and produces an offline **RC3** candidate plus a
final physical-acceptance procedure. It fixes the routing-proxy thread-per-
request RSS growth, validates original-UI Generate/Export with the real local
MCU builder, investigates the isolated Moonraker timeout, builds a conditional
minimal-write (no U-Boot image) SWU alongside the full vendor-descriptor SWU,
maps the legacy MCU quarantine impact, adds full-tree release integrity and
loopback-only builder access/non-world-writable data dirs, and validates real
configuration/SQLite migration on disposable copies. No physical device, USB,
printer, MCU or bootloader was touched.

- [Phase 3E RC3 report](docs/PHASE3E_RC3.md)
- [Phase 3E physical acceptance and recovery](docs/PHASE3E_ACCEPTANCE_RECOVERY.md)
- [Minimal-write SWU evaluation](docs/PHASE3E_SWU_MINIMAL_WRITE.md)
- [Moonraker timeout investigation](docs/PHASE3E_MOONRAKER_TIMEOUT.md)
- [Legacy MCU quarantine impact](docs/PHASE3E_QUARANTINE_IMPACT.md)
- [Real configuration migration validation](docs/PHASE3E_MIGRATION_VALIDATION.md)
- [Phase 3D RC2 report](docs/PHASE3D_RC2.md)

## What is here

| Path | Contents |
|---|---|
| `docs/` | Phase 0C-2 baseline reports and the seven Phase 0C-3 reports |
| `tools/` | Reproducible build, probe, lifecycle, physical-test-preparation and verification scripts |
| `tests/` | Portable-shell and QML simulation harnesses (sanitized) |
| `sources/upstream/` | Pinned upstream metadata, requirements and the small python-can sdist |
| `artifacts/phase0c3/` | Selected sanitized evidence: clock results, QEMU/full-system logs, lifecycle self-test, port mapping, firmware-fit result and CORS check |
| `artifacts/phase0c2/` | Selected sanitized baseline evidence referenced by the reports |
| `artifacts/phase0c4/` | Offline runner-rehearsal harness and results |
| `artifacts/phase0c5/` | Sanitized evidence for the failed first preflight attempt and the successful Phase 0C-5 physical runtime test |
| `artifacts/phase1/` | Sanitized Phase 1 hash manifests for the raw backup set, encrypted vault and official recovery resources |
| `artifacts/phase2/` | Sanitized Phase 2 MCU-family, build-result, source-comparison and prebuilt-firmware summaries |
| `artifacts/phase2b/` | Phase 2B UI screenshots, 15-test log, 38-profile coverage result, sanitized flow evidence and storage measurements |
| `artifacts/phase2c/` | Phase 2C UI evidence/screenshots, 19-test + proxy-test logs, size/map comparison, ARM64 coverage, actual combined rootfs fit and native rehearsal |
| `mcu_builder/` | Hardened versioned offline Klipper v0.14.0 MCU builder (session-scoped service, board eligibility, target ARM64 helper/shim, routing proxy) |
| `tools/phase2c_native_builder/` | Prepared, not executed, native ARM64 device/host experiment scripts with ownership, cleanup, metrics and stock monitoring |

## Phase 2C reports

- [Phase 2C engineering report](docs/PHASE2C_ENGINEERING_REPORT.md) — hardening, offline UI validation, tests, packaging and prepared native experiment.
- [Native ARM64 builder report](docs/NATIVE_ARM64_BUILDER_REPORT.md) — target-equivalent environment, 36/38 ARM64 coverage and remaining limits.
- [Firmware size comparison](docs/FIRMWARE_SIZE_COMPARISON.md) — exact 36,444 vs 43,812 B explanation and canonical vendor toolchain.
- [Board eligibility matrix](docs/BOARD_ELIGIBILITY_MATRIX.md) — separated structural/config/board/hardware eligibility; Ender-3 S1 Plus profile only.
- [Combined rootfs fit](docs/COMBINED_ROOTFS_FIT.md) — actual 488,062,976 B SquashFS fit, extraction and post-UDISK-loss regeneration.
- [Native builder test plan](docs/NATIVE_BUILDER_TEST_PLAN.md) — prepared first reversible ARM64 physical experiment; not executed.

## Phase 2B reports

- [Phase 2B engineering report](docs/PHASE2B_ENGINEERING_REPORT.md) — builder implementation, original-UI Generate/Export demonstration, crystal evidence, tests, limits.
- [MCU builder tested support matrix](docs/MCU_BUILDER_TESTED_MATRIX.md) — 32/38 profiles built; six explicit small-flash v0.14 limitations.
- [MCU builder storage budget](docs/MCU_BUILDER_STORAGE_BUDGET.md) — measured lab builder, target-device packaging, UDISK and 512 MiB rootfs fit.

## Phase 2 reports

- [Original MCU builder audit](docs/ORIGINAL_MCU_BUILDER_AUDIT.md) — frontend/Qt/Django-Cython/native workflow, local/remote/prebuilt/source mechanisms and regression evidence.
- [Legacy feature regression report](docs/LEGACY_FEATURE_REGRESSION_REPORT.md) — visible controls vs successful compilation vs firmware generation vs flashing.
- [MCU builder architecture](docs/MCU_BUILDER_ARCHITECTURE.md) — versioned offline build environments, UI-contract preservation, storage and update policy.
- [Supported motherboard matrix](docs/SUPPORTED_MOTHERBOARD_MATRIX.md) — original family/model inventory, Ender-3 S1 Plus settings and prebuilt assets.
- [Offline firmware generation test](docs/OFFLINE_FIRMWARE_GENERATION_TEST.md) — official, custom, repaired-custom and v0.14.0 prototype build results.

## Phase 1 reports

- [Device storage map](docs/DEVICE_STORAGE_MAP.md) — eMMC/PARTITION geometry, filesystem roles, A/B slots and persistent data.
- [Backup verification report](docs/BACKUP_VERIFICATION_REPORT.md) — read-only acquisition, SHA-256 manifests, offline validation, encryption/decryption checks and live-consistency limits.
- [Stock recovery guide](docs/STOCK_RECOVERY_GUIDE.md) — verified official Creality recovery/update resources and documented procedures; not executed.
- [Legacy recovery plan](docs/LEGACY_RECOVERY_PLAN.md) — existing V1.11.04 preservation and recovery decision tree.
- [Printer integration plan](docs/PRINTER_INTEGRATION_PLAN.md) — Ender-3 S1 Plus/MCU compatibility and reversible plan.
- [Project state](docs/PROJECT_STATE.md) — current project state and outstanding engineering corrections.

## Reports

- [Phase 0C-3 hardening report](docs/PHASE0C3_HARDENING_REPORT.md)
- [Clock compatibility report](docs/CLOCK_COMPATIBILITY_REPORT.md)
- [Extended stability report](docs/EXTENDED_STABILITY_REPORT.md)
- [Runtime lifecycle design](docs/RUNTIME_LIFECYCLE_DESIGN.md)
- [Factory reset recovery](docs/FACTORY_RESET_RECOVERY.md)
- [Physical test plan](docs/PHYSICAL_TEST_PLAN.md)
- [Phase 0C-5 physical runtime report](docs/PHASE0C5_PHYSICAL_RUNTIME_REPORT.md)
- [Phase 0C-4 runner corrections and rehearsal](docs/PHASE0C4_PHYSICAL_RUNNER_REHEARSAL_REPORT.md)
- [Project state](docs/PROJECT_STATE.md)
- Phase 0C-2 context: [runtime report](docs/PHASE0C2_RUNTIME_REPORT.md),
  [compatibility matrix](docs/RUNTIME_COMPATIBILITY_MATRIX.md),
  [resource budget](docs/RESOURCE_BUDGET.md),
  [reproducible build](docs/REPRODUCIBLE_BUILD.md)

## Sanitization and privacy

This public branch deliberately does **not** contain:

- original Creality firmware images, extracted proprietary rootfs trees or
  vendor binary components;
- raw device evidence that includes device identifiers, MAC addresses, network
  details, credentials or private keys;
- the private encrypted evidence archive or its passphrase/key.

Those materials are maintained separately in a private encrypted archive with
verified hashes. No credentials or private keys are present in this branch.
Reports may link to raw evidence held in that private archive; those links are
intentionally not resolvable from this sanitized branch.

## Reproducibility notes

- Runtime artifacts use the pinned Python 3.12.16, Klipper v0.14.0 and
  Moonraker v0.11.0 metadata under `sources/upstream/`.
- `python-can==3.3.4` is resolved from its official sdist (not a binary wheel);
  see the hardening report and `artifacts/phase0c3/python-can-*` logs for the
  wheel hash, dependencies and virtual-CAN test.
- The clock guard is private to the modern runtime under
  `site/guard/sitecustomize.py`; original system Python and kernel are not
  modified.
- One approved 600-second isolated physical runtime validation completed in
  Phase 0C-5. Its scripts refuse to run without explicit confirmation and never
  modify vendor startup scripts or services unless explicitly authorized; the
  completed test left stock services and configuration unchanged.
- Phase 1 backup tools under `tools/c3_phase1_*.py` use explicit host/key/path
  arguments or environment variables. Raw device content, encryption keys and
  the encrypted vault are not in this branch.
- The Phase 2 prototype `tools/c4_phase2_build_mcu.py` builds an MCU firmware in
  a caller-provided disposable arm64 vendor rootfs; it does not contact a device
  or the network. The v0.14.0 prototype uses the pinned Klipper source and a
  `cpp` shim; no firmware binaries are committed here.
- Phase 2B's `mcu_builder/` includes the pinned complete Klipper source and a
  Dockerfile for an isolated lab image. No firmware binaries or private device
  data are committed. The `tests/phase2b` scripts are lab-only and never contact
  the real printer, real device or remote compile service.
- Phase 2C's native ARM64 preparation uses the vendor toolchains and a private
  Python 3.12 runtime and passed offline rehearsal only in that phase. Phase 2D's
  self-contained temporary-runtime runner, continuous monitor, cleanup/recovery
  path and host orchestrator passed all 12 offline scenarios; one temporary
  native STM32F401 build was then performed on the approved Ender-3 S1 Plus and
  removed. No firmware binaries, device identifiers, credentials, keys or raw
  private evidence are committed here.

## Status

- Architecture: Candidate A selected; Debian/Alpine/Buildroot alternatives
  frozen.
- Offline modern runtime, original frontend/backend integration and two-hour
  stability evidence: recorded in the reports.
- The corrected preflight update-detection logic and offline regression/rehearsal
  results are preserved in `artifacts/phase0c4/` and the Phase 0C-4 report.
- **Physical runtime test: PASS** — one approved 600-second isolated validation
  completed with stock services/configuration preserved; see the Phase 0C-5
  report. Firmware deployment was not performed and remains a future phase.
- **Phase 1 preservation: complete** — read-only full-device backup, encrypted
  vault, decryption/restoration checks, storage map, official recovery-resource
  verification and printer-integration planning are recorded in the Phase 1
  reports. No restore or flash was attempted; RPMB was unreadable and is an
  explicit gap.
- **Phase 2 MCU builder audit: complete** — the original feature is a combination
  of local STM32 cross-compilation, remote non-STM32 compilation, prebuilt
  assets and one embedded Klipper source tree. The current custom V1.11.04 UI
  still shows the controls but its STM32 local compile fails because
  `/usr/share/klipper/lib` and `cpp` are absent. Official 54.20 and the pinned
  Klipper v0.14.0 prototype build STM32F401 successfully offline. No physical
  flashing occurred.
- **Phase 2B original-UI firmware builder: working prototype** — 15 automated
  tests pass; 32 of 38 MCU profiles build in a full coverage run; six
  small-flash profiles exceed pinned Klipper v0.14 code size. The original UI
  Generate/Export flow produced and hash-verified an STM32F401 Ender-3 S1 Plus
  build (`klipper.bin`, 43,812 B) and an AVR ATmega2560 build (`klipper.elf.hex`,
  125,735 B) to simulated USB. Ender-3 S1 Plus 8 MHz HSE crystal is verified.
  The builder is not installed on the device; RP2040 requires a target host
  `g++`/helper, and six small-flash models remain explicit v0.14 limitations.
  No physical flashing, live service cutover or persistent device modification
  occurred.
- **Phase 2C MCU builder hardening and native ARM64 preparation: complete
  offline** — session-scoped identity replaces the global fallback; eligibility
  requires a verified board profile; the 36,444 vs 43,812 B size delta is
  explained by compiler version; target-equivalent ARM64 coverage is 36/38 with
  the vendor toolchain; original-UI STM32 and AVR Generate/Export plus
  failure/recovery pass; the measured combined SquashFS fits 512 MiB with
  46.55 MiB headroom. The native physical experiment is prepared and rehearsed
  only. No physical device writes/execution, flashing, printer commands,
  service cutover or persistent installation occurred.
- **Phase 2D native builder corrections and conditional physical validation:
  complete** — all 12 offline scenarios passed with external sentinels
  unchanged. Exactly one temporary native STM32F401 build was executed on the
  approved Ender-3 S1 Plus (65.959 s, 43.175 °C maximum, 36,444 B
  `klipper.bin`), exported only inside the owned temporary root and removed.
  Effective configuration, ELF structure and size match the ARM64 rehearsal;
  stock services/configuration remained continuous. No MCU connection/flashing,
  G-code, external USB export, UI/nginx change, firmware/bootloader update,
  service cutover or persistent installation occurred. See
  [PHASE2D_NATIVE_BUILDER_REPORT.md](docs/PHASE2D_NATIVE_BUILDER_REPORT.md).
- The device's A/B slots both contain the custom V1.11.04 rootfs; there is no
  stock fallback slot. The V1.11.04 image is not an official supported
  PhoenixSuit image.
- Firmware deployment/factory-reset activation: future phase; factory-reset
  recovery strategy is documented.
- Phase 0C-1 physical USB gate remains open until separate physical validation.
