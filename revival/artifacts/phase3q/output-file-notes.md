# Phase 3Q RC10 evidence file notes

All files in this directory are sanitized offline evidence. Private absolute
paths are replaced by placeholders (for example `<RC10_BUILD>`,
`<RC10_FINAL_ROOTFS>`, `<RC10_INPUTS>`); no credentials, serial numbers, MAC
addresses, proprietary binary payloads, user G-code, private keys or raw
device logs are included. The private firmware binaries/config.ini stay
outside Git under `<private-bundle>/rc10`.

## Build, manifests and audit

* `rc10-rootfs-manifest.json`, `rc10-swu-manifest.json`,
  `rc10-swu-minimal-manifest.json`, `rc10-img-manifest.json`: final RC10
  `1.0.6.54.30` artifact manifests with hashes, slot effects and validation
  metadata.
* `rc10-overlay-manifest.json`: final extracted RC10 rootfs managed-overlay
  manifest (18 desired files + 2 helper hashes).
* `rc10-final-audit.json` / `.log`: `phase3q_rc10_audit.py` final offline audit
  (`AUDIT_RC=0`) covering rootfs/overlay/helpers, OTA/TLS, BootGuide, Sprite
  UI, M25/extruder hooks, multiprinter readiness guard, nginx status route and
  package/manifest hashes.
* `rc10-build.log`: sanitized final build log.
* `rc10-release-scan.json` / `.log`: `phase3d_release_scan.py` over the final
  extracted rootfs; 21,720 of 21,765 files scanned, 0 unresolved, 5 benign
  stock `private_key` pattern hits in stock vendor libraries. Large files and
  symlinks are counted but not content-scanned (see `limitations`).
* `rc10-slot-effects.json`: full/minimal SWU, IMG and audit slot policy views.
* `rc10-artifact-checksums.sha256`: SHA-256 labels for the final private
  artifacts; the complete private bundle has its own verified `SHA256SUMS`.

## Rehearsals (disposable chroot/overlay; not physical procd/PID1 or eMMC)

* `rc10-overlay-rehearsals.json` / `.log`: final-rootfs overlay migration
  rehearsals, 7/7 cases (clean, RC9, RC7, phase3k live, RC6, RC4 routing proxy,
  unknown custom conflict fail-closed).
* `rc10-runtime-rehearsals.json` / `.log`: final-rootfs chroot runtime boot
  cases `factory_reset_stale_ready`, `rc8_fallback_to_rc10` and
  `rc9_fallback_to_rc10`; includes boot/reboot timings, markers, identity and
  readiness evidence. No physical boot, bootloader, eMMC or PID1 claim.

## Real pinned-component labs (still offline/disposable)

* `rc10-m25-lab-result.json` / `.log`: real pinned Klipper/Moonraker +
  host-MCU simulator: M25 pause_resume state, snapshot RESUME, invalid RESUME
  400/error, standard pause/resume/cancel and local event records.
* `rc10-extruder-lab-result.json` / `.log`: real pinned Klipper/Moonraker
  stock extruder get/set, Sprite 7.5 / 1:1, invalid case rejection without
  Klipper shutdown, SAVE_CONFIG backup/restart readback and busy-print guard.
* `rc10-upload-lab-result.json` / `.log`: two real Moonraker instances sharing
  the gcode root (slot1 unconfigured, slot2 Klipper ready): upload-only,
  wrong-slot 409 with slot/port, shared file visibility, slot-2 start and
  busy-slot 409. Not a four-printer physical lab.
* `rc10-nginx-lab-result.json` / `.log`: stock ARM64 nginx config test, six UI
  listener blocks serving packaged HTML and `/sonicpad/runtime-status`
  returning fixture identity JSON with `no-store` in a loopback namespace.
  No vendor Qt UI or physical browser was launched.

## Regression logs and source binding

* `full-suite-tools.log`: `unittest discover` tools suite (273 tests,
  skipped=1); `routing-proxy.log` (24 tests); `real-klipper-catalog.log`
  (49/49 real pinned Klipper catalog configs); `phase3q-new-tests.log` (9 new
  RC10 unit tests).
* `build-inputs.json`, `source-hashes.json`: input hashes, source baseline and
  remediation commits, and hashes of the audited RC10 source/tool files.
* `feature-parity-matrix.csv`, `parity-summary.json`,
  `remediation-ledger.csv`: all 120 reviewed rows, counts, dispositions and
  remaining gates; updated in the documentation commit.

The private bundle's `rc10-private-SHA256SUMS.txt` is a copy of the verified
private `SHA256SUMS`; binaries remain outside Git.
