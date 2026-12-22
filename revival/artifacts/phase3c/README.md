# Phase 3C RC1 evidence

These files are sanitized summaries of local runs on a disposable Linux
filesystem and the ARM64 chroot. They contain no device credentials, private
firmware binaries, printer calibration data or user configuration values.
Private RC1 images and SWU/config files are retained outside this repository
under `artifacts/phase3c/private/rc1/`.

- [rc1-rootfs-manifest.json](rc1-rootfs-manifest.json) — rootfs patches, key
  file hashes, size/headroom and compatibility directory list.
- [rc1-swu-manifest.json](rc1-swu-manifest.json) — final SWU/config metadata,
  official kernel/U-Boot hashes and stock `swupdate --check` result.
- [rc1-lab-result.json](rc1-lab-result.json) — final real-component integrated
  lab: Klipper, Moonraker, stock Ender-3 S1 Plus config (simulated MCU
  dictionaries), real Django, nginx, builder STM32 and AVR builds/exports.
- [rc1-health-monitor.json](rc1-health-monitor.json) — steady-state health
  sample with active-release process validation and 1 s monotonic cadence.
- [rc1-health-trial-commit.json](rc1-health-trial-commit.json) — trial commit
  with real services and active-release process validation.
- [rc1-health-trial-rollback.json](rc1-health-trial-rollback.json) — failed
  trial rollback state from the disposable rootfs.
- [rc1-release-update.json](rc1-release-update.json) — rc1/rc2 update,
  activate, commit and rollback summary.

Build and validation commands are in
[PHASE3C_RC1.md](../../docs/PHASE3C_RC1.md).
