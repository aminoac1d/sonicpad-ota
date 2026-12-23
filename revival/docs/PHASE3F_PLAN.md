# Phase 3F — BootGuide restoration, MCU optimization and RC4

Owner-approved engineering scope, 2026-12-24. Baseline RC3: 3d04a58b2a4f3cf1f62e20a0cf7fae519dd513a6. Branch: phase2d/native-builder-corrections. Read PHASE3E_RC3.md, PHASE3E_ACCEPTANCE_RECOVERY.md, PHASE3E_QUARANTINE_IMPACT.md and associated evidence first. Inspect local status and remote ancestry; preserve unfinished work, never reset or clean. Integrate this documentation commit without discarding local work.

## Objective and constraints
Preserve original Creality UI and all supported printer workflows with pinned Klipper v0.14.0 (c9559fa04ec6b11fb1a9a1610903546319fcf310), modern Moonraker and Python. Normal installation must use a standard USB flash drive and original update interface; owner has a recovery cable, emergency recovery only. No physical device access, flashing, USB writes, printer commands or bootloader modifications in this phase. Preserve RC1–RC3, stock firmware, private vaults and backups. No public firmware release.

## 1. Restore BootGuide
RC3 reports 40/50 card models silently fail firmware copy and 10/50 line-write models lack inputs after quarantine of 32 legacy assets. Audit every model and alias, exact board revision, MCU, clock, bootloader offset, transport, filename, packaging and export/direct-flash mechanism. Use stock configs, vendor evidence and upstream board configs; never infer board identity from model name alone. Prioritize Ender-3 S1 Plus (verified CR-FDM-V24S1-301, STM32F401, 8 MHz HSE, 64 KiB bootloader, USART1 PA10/PA9, 250000 baud). Replace legacy asset paths with version-matched binaries only where proven; retain originals quarantined. Investigate MKS-XOR and unsupported vendor targets. Preserve selection, config install, automatic preparation, SD/USB export and supported direct flashing, original appearance and Firmware Tools Generate/Export. Explicitly block unsupported/ambiguous targets and report copy/build/export errors; no false success or stale binary fallback. Validate actual bytes, packaging and manifest identity, not merely UI rendering.

## 2. Small-flash engineering
Reported baseline overflow: STM32F042 5,202 B; SAMD21E15 7,174 B. Determine whether each is a real BootGuide board or generic builder profile; do not assume either is a main printer board.

Research verified 2026-12-24:
- https://www.klipper3d.org/Releases.html and https://klipper.discourse.group/t/klipper-v0-14-0-release/26640 — v0.14 release explicitly expands small-flash code-size options.
- https://github.com/Klipper3d/klipper/blob/master/src/Kconfig — upstream optional-feature menu gated by HAVE_LIMITED_CODE_SIZE; WANT_* controls include ADC, SPI, I2C, PWM and other modules. Master is mutable; inspect pinned source before implementation.
- https://github.com/Klipper3d/klipper/blob/master/src/stm32/Kconfig — upstream F042 default flash 0x8000, RAM 0x1800, limited-code-size selection for flash below 64 KiB. Confirm exact chip and application boundaries; total flash is not necessarily usable flash.
- https://klipper.discourse.group/t/region-rom-overflowed-region-text-overflowed/23365 — community knowledge base explains board-specific optional-feature selection, not universal safe settings.
- https://klipper.discourse.group/t/firmware-oversize/17610 — community example of compilation size reduction, explicitly not physically tested.
- https://www.klipper3d.org/Bootloaders.html — SAMD21 bootloader offsets vary by board; do not assume Arduino Zero or M0 layout.
- Earlier discussion lead https://klipper.discourse.group/t/error-after-klipper-firmware-0-13-update/24472/22 remains unverified in this review; verify before relying on it.
These references establish a supported approach, not a proven fix for the exact F042/E15 profiles. Verify pinned src/Kconfig, src/stm32/Kconfig, src/atsamd/Kconfig, Makefiles, linker scripts, upstream regression configs and board documentation; record exact commit permalinks.

Execution order:
1. Reproduce baseline with canonical toolchain and exact .config; verify part suffix, flash/RAM, reserved regions, linker map, flags and actual loadable sections.
2. Benchmark compatible GCC versions, -Os, LTO and section garbage collection where supported; check existing flags first. Preserve functionality, native builder compatibility and reproducibility. Do not assume LTO is safe with Klipper command generation or timing.
3. Produce ELF section, linker map and per-symbol comparisons; validate flash and RAM/stack budgets.
4. Audit pinned HAVE_LIMITED_CODE_SIZE and optional-feature dependencies. Derive required commands from board wiring, stock and upstream configs, supported peripherals and workflows; preserve thermal safety, motion, endstops and required communication. Disable only demonstrably unnecessary optional modules, with explicit per-board capability manifest and rationale; generic unknown-board profiles must not silently become reduced-feature builds.
5. Verify command dictionaries, host/MCU compatibility, startup, timing constraints and reproducibility. Distinguish compile/static/simulated evidence from hardware evidence. No bootloader offset change, required-feature removal, Klipper downgrade or permanent fork without explicit owner approval. If no verified fit, report exact blocker and fail closed.

## 3. Future firmware pipeline
Version-pin source/toolchain and board profiles; reproducibly generate assets and manifests (source, config, toolchain, board identity, required features, flash boundaries, SHA-256, command dictionary and packaging). Verify host/MCU compatibility. Stage runtime and matching assets atomically with rollback; no stale asset exposure on update failure. Preserve native Firmware Tools and existing runtime safeguards. Never auto-flash printer MCU as a side effect of runtime update.

## 4. Acceptance tests
All 50 models: matrix with board evidence, build result, artifact hash, UI selection/config installation, actual copy/export byte verification, simulated direct flash where applicable, explicit unsupported/error status and physical verification status. Test original UI lab end-to-end including Ender-3 S1 Plus, Firmware Tools STM32 and AVR, failure paths and stale-session protection. Preserve RC3 full-tree integrity, loopback builder access/body limits, bounded proxy workers, migration, multi-printer guards and four-instance operation. Run full regression suite and targeted tests; validate final extracted image, boot seed, four instances/WebSockets, migration on disposable copies of preserved real data, leakage scan. Avoid unnecessary repetition of unrelated long tests. Physical qt-browser/procd/MCU remain gates, not offline passes.

## 5. RC4 packaging
Build private SquashFS and USB SWU with matching config.ini, stock swupdate --check, hashes, partition headroom and manifests. Retain full and minimal-write variants only if justified; full vendor descriptor rewrites U-Boot even when identical, minimal variant is conditional on verified compatible official 54.20 slot and separate approval. No bypass of verification. Document compatibility and recommend safest proven path; preserve known-good slot and recovery assets. Do not claim automatic A/B fallback.

## 6. Owner physical acceptance preparation
Provide simple USB formatting, exact files/paths, original update procedure, expected screens, first boot and health checks, original UI BootGuide and Firmware Tools, Ender-3 S1 Plus MCU installation and controlled printer tests. Document stop conditions, backups, known-good official 54.20 slot, verified FEL/UART recovery prerequisites, and emergency cable recovery. Current physical slot and recovery capability must be confirmed in a separately authorized preflight before any write; cable ownership alone is not proof. No physical actions now.

## 7. Execution and deliverables
Execute autonomously through implementation and offline validation, not investigation only. Preserve existing work. Sanitize all output, strip NUL/control characters, bound logs, never inject raw binaries. Commit/push code, documentation and sanitized evidence only; private firmware stays outside Git. Deliver PHASE3F_RC4.md, 50-model compatibility matrix, MCU optimization report with before/after sizes and pinned references, reproducible generation pipeline, UI evidence, private RC4 USB package and hashes, physical acceptance/recovery guide, remaining limitations and GO/CONDITIONAL GO/NO-GO recommendation. Do not label incomplete original workflows as restored; distinguish reference-device readiness from universal support. No physical write or public release without owner approval.
