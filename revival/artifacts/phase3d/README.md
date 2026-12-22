# Phase 3D RC2 evidence

All files here are sanitized summaries or original/synthetic UI screenshots
created in the disposable offline lab. No device serial, credentials, printer
calibration or user configuration data are included. Private firmware/SWU
images remain outside the repository under `artifacts/phase3c/private/rc2/`
on the build machine (RC1 remains in `.../private/rc1/`).

- `rc2-rootfs-manifest.json` — final RC2 rootfs patches, key file hashes,
  SquashFS size/headroom, legacy MCU quarantine summary.
- `rc2-swu-manifest.json` — final RC2 SWU/config.ini metadata, stock
  `swupdate --check` result, official kernel/U-Boot hashes.
- `rc2-four-instance-short.json` — short four-instance real Klipper/Moonraker,
  builder and proxy lab run (4 samples, 15 s interval).
- `rc2-final-image-lab.json` — two-sample four-instance lab on the extracted
  final SquashFS with a successful `service_control.verify_all` for all four
  slots after the dotted-init-name fix.
- `release-scan.json` — leakage scan of the final rootfs (0 unresolved hits;
  stock vendor PEM-format constants listed as known benign).
- `final-tests.log` — 38-test final run output.
- `rc2-stability-summary.json` and `rc2-stability-series.csv` — 2-hour
  four-instance integrated stability run (30 s sampling).
- `legacy-db-migration-test.json` — LMDB → SQLite migration/integrity/
  preservation/idempotence test under vendor Python 3.7.
- `legacy-mcu-audit.json` + `legacy-mcu-quarantine-README.md` — the 32 legacy
  prebuilt MCU assets, hashes/format/status, and quarantine rationale.
- `ui/` — original Fluidd Pad/QML FirmwareTools screenshots and sanitized UI
  logs; see `ui-evidence.json` for verified vs. not-verified items.

Test commands are in `revival/docs/PHASE3D_RC2.md`.
