# Phase 3N RC8 candidate evidence files

All files here are sanitized (private build/rehearsal host paths replaced by
placeholders; hostname/LAN IP redacted). Raw vendor-containing packages and
unsanitized private manifests remain outside Git at
`H:\Ai projects\SonicPad\artifacts\phase3c\private\rc8`.

- `offline-validation.json` — final test totals, real/fixture/static
  boundaries, candidate summary and rehearsal results.
- `rc8-release-summary.json` — candidate identity, hashes, slot effects,
  build inputs and stop-state summary (same summary also in the private
  bundle evidence).
- `rc8-artifact-checksums.sha256` — SHA-256 of the seven private candidate
  package files (private-bundle relative paths).
- `rc8-slot-effects.json` — exact full/minimal SWU and PhoenixSuit IMG slot
  effects and rollback/overlay notes.
- `build-inputs.json` — frozen stock/runtime/kernel/U-Boot/build inputs and
  toolchain facts.
- `source-hashes.json` — SHA-256 of changed/new Phase 3N tooling and tests.
- `rc8-final-audit.json` — final extracted rootfs/package audit (`ok: true`;
  local private paths sanitized).
- `rc8-release-scan.json`, `rc8-release-scan.log` — rootfs leakage scan;
  zero unresolved hits, 21,719 files scanned of 21,764 (45 large skipped).
- `rc8-rootfs-manifest.json`, `rc8-swu-manifest.json`,
  `rc8-swu-minimal-manifest.json`, `rc8-img-manifest.json`,
  `rc8-overlay-manifest.json` — sanitized private manifests.
- `overlay-rehearsals.json` — 6/6 disposable overlay migration cases.
- `rehearsal-factory-reset.json`, `rehearsal-rc7-live.json`,
  `rehearsal-rc4-fallback.json` — 3/3 vendor-Python chroot boot/trial/
  rollback/reboot rehearsals.
- `service-lab.json` — loopback-only ARM64 Klipper/Moonraker/host-MCU service
  lab, API results, simulated print states, bounded logs and storage.
- `rc7-reconciliation.json`, `rc7-private-sha256sums-check.log` — preserved
  RC7 bundle recheck (14/14 OK) and overlay legacy-hash reconciliation.
- `matrix-reconciliation.json` — all 113 matrix rows reviewed; only
  SYSTEM-008 and SYSTEM-020 changed classification.
- `phase3n-full-suite-tools.log` (247 OK, skipped=1),
  `phase3n-routing-proxy.log` (24 OK), `phase3n-real-klipper-catalog.log`
  (49/49 OK), `phase3n-new-tests.log` (7 OK).
- `rc8-build.log` — sanitized offline build log.
- `rc8-private-SHA256SUMS.txt` — copy of the private bundle's complete
  SHA256SUMS for independent verification.

No physical device, USB media, camera, AI, cloud, printer, MCU hardware or
automatic recovery policy was used. These files are offline candidate evidence
for owner review, not a physical acceptance or release approval.
