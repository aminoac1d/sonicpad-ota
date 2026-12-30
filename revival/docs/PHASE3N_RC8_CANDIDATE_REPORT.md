# Phase 3N — RC8 private acceptance candidate report

**Date:** 2026-12-30 (offline build and validation only; no live device,
camera, AI, cloud, USB media, block device, flash, reboot or FEL operation).

**Verdict:** **PRIVATE ACCEPTANCE CANDIDATE — OFFLINE GO for owner review and
separately approved physical validation only.** RC8 `1.0.6.54.28` is built,
internally audited, rehearsed on disposable overlay/chroot copies, and preserved
as a private bundle. It is **not released, not installed, not flashed and not
approved for physical use**. Physical acceptance is Phase 3N-B under separate
owner approval; final release is a later decision.

**Baseline:** `b0eae4a` (`docs: define offline RC8 acceptance candidate and
physical stop gate`, descendant of `a1ba37f`) on
`phase2d/native-builder-corrections`, plus the Phase 3N tooling/evidence
changes in the candidate commit on this branch.

## 1. Scope and stop state

Phase 3N consolidated the audited Phase 3I/J/K/M/M.1/M.2 changes into a fresh
versioned candidate, without touching the repaired live RC7 device. This
report satisfies the offline plan at
[PHASE3N_RC8_CANDIDATE_PLAN.md](PHASE3N_RC8_CANDIDATE_PLAN.md).

- Built: RC8 SquashFS rootfs, RC8 versioned runtime release archive, full and
  minimal USB SWU packages with matching `config.ini`, and a standalone
  PhoenixSuit IMAGEWTY v3 IMG.
- Audited: extracted rootfs, embedded release archive, both SWUs, IMG
  integrity/checksums/immutable payloads and partition fit; release scan for
  private paths/credentials/user data.
- Rehearsed: disposable overlayfs/chroot migrations from clean, RC4, RC6,
  RC7 and actual Phase 3K repaired live overlay patterns; empty-UDISK seed,
  RC4/RC7 fallback trials, rejected-trial rollback, runtime-ready refresh and
  reboot; isolated ARM64 Klipper/Moonraker service/API/print-control lab.
- **Not done:** any physical install/cold boot/print/camera/multi-MCU/FEL
  operation, USB write, device contact, cloud enablement, automatic recovery
  policy enablement, browser/original vendor UI run, or final release.

## 2. Candidate identity and private bundle

Private bundle (outside Git):
`H:\Ai projects\SonicPad\artifacts\phase3c\private\rc8` — 2.5 GiB,
`SHA256SUMS` covers all 17 files including manifests/evidence.
The historical RC7 bundle at
`H:\Ai projects\SonicPad\artifacts\phase3c\private\rc7` was not modified;
`sha256sum -c SHA256SUMS` passed 14/14 entries
([log](../artifacts/phase3n/rc7-private-sha256sums-check.log)).

| Private file | Bytes | SHA-256 |
|---|---:|---|
| `full/t800-sonic_lcd-ab_1.0.6.54.28.swu` | 502,510,080 | `f9b15224569821295153d0720014a5390e82f74963c2040c7ebeae3ac2f90d5b` |
| `full/config.ini` | 195 | `37503350d8ef35a3eb7eecf92a4b838f39ed809d15cb6c2c6de108db34b8c88c` |
| `minimal/t800-sonic_lcd-ab_1.0.6.54.28.swu` | 501,493,760 | `16c420fb90fd3168b1b006f53df6da722a755a5a846decaedec0459fd2ff7343` |
| `minimal/config.ini` | 195 | `23c0eead5ea233aadc76cc84e526d1659e420f963618a08be0e4c66024e9b125` |
| `img/t800-sonic_lcd_uart0-1.0.6.54.28.img` | 1,010,450,432 | `21d952bca18cf0de06115ccdc8ed71b4cfe47289521bf60253e3f35c7002ee56` |
| `rootfs/rc8.sqsh` | 490,520,576 | `091e492950fd361679b1c8eb5327fb893ece4f3838c00d348394dd6064cc45b6` |
| `rootfs/release-rc8.tar.gz` | 103,284,312 | `e1faec8c4214aacd327486ac84ef9584bb80665d9758618924e4e700e80eac06` |

SWU MD5s: full `10ed977e11ff83589ad4fc462f9bb049`; minimal
`05f5a2cbdf24be7371e6fabea7570b5b`. Rootfs headroom: **46,350,336 B** of the
536,870,912 B partition. Package files are private/vendor-containing; Git
contains only sanitized metadata and manifests
([checksums](../artifacts/phase3n/rc8-artifact-checksums.sha256)).

Reproduce with:

```sh
python3 revival/tools/phase3_build_rc8.py \
  --runtime <private>/runtime-bundle-c3.tar.gz \
  --builder <private>/mcu_builder \
  --official-rootfs <private>/official-1.0.6.54.20 \
  --official-swu-dir <private>/swu \
  --bootguide-assets <private>/bootguide-stage \
  --recovery-template <private>/recovery-template.img \
  --work <private>/rc8-build
```

The build wrapper selects `--version rc8`, `--swu-version 1.0.6.54.28`,
`--rootfs-version 1.0.6.54.28-rc8`, OTA isolation, validated hotfixes and the
RC8 architecture flag; the IMG requires an explicit recovery template.

## 3. Frozen inputs and toolchains

Detailed hashes are in
[build-inputs.json](../artifacts/phase3n/build-inputs.json) and
[source-hashes.json](../artifacts/phase3n/source-hashes.json).

- Stock reference: official Creality Sonic Pad V1.0.6.54.20 archive, 407,166,234
  B, SHA-256 `c3fe60aba85ce73b6cfcd98380608097932cafa54b8819fa40366fe21ab41293`
  (preserved reference in
  [stock-reference-freeze.json](../artifacts/phase3l/evidence/stock-reference-freeze.json)).
- Official SWU inputs: kernel
  `f2c44754c5ebe646f490d2084596ad8ce757bedaa8e83b33735e809fd91f54f9`;
  U-Boot `75cafea0a6ad175bbda7cf9521634460adc5a3dee107f91dfba4e780f6fa4b8e`;
  sw-description `fc0d1a75b772dcb45abc92b8812085502a9f48d230f9233c2e32b55df3d76f86`.
- Recovery template:
  `d9247da6653d2f2e5af3082d65d5a88d24b6ef8e07ce63f5a11f0d0de924cef7`.
- Runtime bundle: `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`
  (matches `phase3_release.pins()`).
- Runtime/Klipper/Moonraker pins: commit
  `c9559fa04ec6b11fb1a9a1610903546319fcf310`; source archive
  `ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03`;
  Python archive `3f586c9162b48998394204cd1f95c5fcdcedc5aa0a250130691779804a39d202`.
- BootGuide installed manifest
  `66642e11d445610f48ba67d6b531ec44dab0e84bb1d5b2751ec973d5d61a8fc3`
  (20 asset files, 2 directory assets, 50 models).
- Build/rehearsal host: WSL Ubuntu x86_64, Python 3.14.4 for orchestration;
  target-equivalent ARM64 chroot with vendor Python 3.7.8 and staged Python
  3.12.16 runtime. Stock `swupdate v2019.11.0 --check` accepted both SWUs.

The Stage-1 legacy-A fallback byte fixtures used in chroot migration rehearsal
were copied from the official stock init scripts because the live Phase 3J
backup bytes were not published; the Phase 3K live backup manifest confirms
the eight guarded legacy-A paths existed. Migration gates only on existence
and preserves their bytes; the rehearsal verified the eight files were
unchanged. This is a rehearsal-limitation note, not a claim about unpublished
live bytes.

## 4. Integration changes in RC8

- Runtime boot/version markers are versioned: `phase3_build_rc8.py`,
  `phase3h_rc7_boot.py` (RC8 schema `sonicpad-phase3n-rc8-boot/1`, RC8
  transactional markers), `phase3_rootfs.py` (RC8 schema
  `sonicpad-phase3n-rc8-rootfs/1`), `phase3_swu.py` (full
  `sonicpad-phase3n-swu/1`, minimal `sonicpad-phase3n-swu-minimal/1`),
  `phase3h_phoenix_img.py` (RC8 schema), and `phase3d_release_scan.py`
  (build-workspace path coverage).
- **Overlay known-shadow repair found during rehearsal:** the RC8 manifest
  initially accepted neither the RC7 packaged `runtime_boot.sh`
  (`3388f195…`), nor the Phase 3J live `runtime_boot.sh` (`be15e34c…`) and
  `health_supervisor.py` (`e9f718c7…`). A real RC7/live upgrade would have
  failed closed on those files. They are now in
  `phase3h_overlay_migration.KNOWN_SHADOWS`; RC7 packaged hashes and Phase 3K
  live managed hashes are accepted 18/18. Regression tests:
  `test_phase3n_rc8.RC8OverlayLivePatterns`.
- **Rollback pointer repair found during rehearsal:** rollback updated
  `current`/`previous`/`.phase3-trial`/rejection state but left the diagnostic
  `state/runtime-ready` `release=` line naming the failed candidate until the
  next boot. `phase3_release.rollback_trial()` / explicit rollback now refresh
  it atomically via `sync_runtime_ready()`; regression:
  `test_phase3n_rc8.RC8RollbackMarker`. Rehearsal confirms rc7/rc4 marker
  refresh before reboot, and reboot regenerates the same state.
- All audited Phase 3I/J/K/M/M.1/M.2 hotfixes are embedded and verified by
  `phase3n_rc8_audit.py`: RC8 architecture, both Moonraker/Klipper loader
  chains, clock guard, current Qt/F103 adapter (`01f2075b…`), native
  multi-printer/status, local event spool, history `list_objs`/count,
  total-time mirror, `saveFramesZip` fix, safety/compat markers, normalized
  health, TLS trust, CORS and OTA isolation.
- **No automatic recovery policy is shipped**; default-disabled transactional
  recovery remains. **External cloud reporting is disabled**; local diagnostic
  bridge only. **CAM-006/007/008 remain blocked** (LIDA AI, SLR/gphoto motion,
  first-layer/flow); stock local camera/timelapse paths are preserved as
  unavailable hardware paths. Lasers/unsupported boards/small-flash
  restrictions remain unchanged.

## 5. Offline checks and results

Evidence: [offline-validation.json](../artifacts/phase3n/offline-validation.json),
[rc8-final-audit.json](../artifacts/phase3n/rc8-final-audit.json),
[rc8-release-scan.json](../artifacts/phase3n/rc8-release-scan.json).

| Check | Result |
|---|---|
| Tools regression suite | **247 tests OK, skipped=1**, 49.196 s ([log](../artifacts/phase3n/phase3n-full-suite-tools.log)) |
| New Phase 3N tests | **7 OK** ([log](../artifacts/phase3n/phase3n-new-tests.log)) |
| Routing-proxy tests | **24 OK**, 3.970 s ([log](../artifacts/phase3n/phase3n-routing-proxy.log)) |
| Real pinned Klipper catalog | **49/49 ready/migrated presets load OK**, 20.725 s with pinned v0.14.0 helper ([log](../artifacts/phase3n/phase3n-real-klipper-catalog.log)) |
| Final rootfs/package audit | **ok: true**; schema `sonicpad-phase3n-rc8-final-audit/1`; full/minimal SWU stock `swupdate --check` passed; IMG 41 entries, 8 V-checksums, 2 env CRCs, 26 immutable segments, both rootfs payloads, partition fit |
| Release leakage scan | 21,719 files scanned of 21,764 (45 large skipped); **0 unresolved hits** in all six categories ([scan](../artifacts/phase3n/rc8-release-scan.json)) |
| Source hashes | changed/new files recorded in [source-hashes.json](../artifacts/phase3n/source-hashes.json) |

The `phase3n_rc8_audit.py` audit and release scan prove offline consistency,
not physical behavior. Stock `swupdate --check` validates the descriptor and
payload framing; it does not write or boot anything.

## 6. Install, overlay and runtime rehearsals

Harness: `revival/tools/phase3n_rc8_rehearsals.py` (root-only disposable
overlayfs + chroot; no device/USB/block-device access). Evidence:
[overlay-rehearsals.json](../artifacts/phase3n/overlay-rehearsals.json),
[rehearsal-factory-reset.json](../artifacts/phase3n/rehearsal-factory-reset.json),
[rehearsal-rc7-live.json](../artifacts/phase3n/rehearsal-rc7-live.json),
[rehearsal-rc4-fallback.json](../artifacts/phase3n/rehearsal-rc4-fallback.json).

### 6.1 Overlay migration — 6/6 cases OK

| Case (real upper pattern) | Result |
|---|---|
| Clean/factory-reset upper | `verified-no-changes`, 0 changes, user sentinel intact |
| RC7 packaged overlay payload | `applied`, 12 changed (6 already current), all 18 effective files desired, backup+manual rollback restored old hashes, sentinels unchanged |
| Phase 3K repaired live overlay (18 actual live/packaged files) | `applied`, 12 changed, all 18 accepted, sentinels/legacy-A files unchanged |
| RC6 packaged pattern (accepted shadows only) | `applied`, 4 changed, 10 accepted shadows already current |
| RC4 live routing-proxy shadow (`11712d31…`) | `applied`, 1 changed, desired OTA-isolated init verified |
| Unknown custom upper hash | **fail-closed conflict**; unknown bytes preserved, no partial update, user/legacy files unchanged |

Interrupted-transaction recovery and rejection paths are additionally covered
by the existing Phase 3I/3M.1 regression tests in the 247-test suite.

### 6.2 Runtime boot/trial/rollback — 3/3 cases OK

Each case ran `/etc/init.d/sonicpad-runtime start` directly (actual shebang and
`rc.common` dispatch) with the real vendor Python release manager inside a
disposable chroot and a separate tmpfs at `/mnt/UDISK`.

| Case | Observed |
|---|---|
| Factory reset / empty UDISK, stale `runtime-ready` | fresh RC8 seeded, `current=releases/rc8`, stale marker replaced, no trial (initial seed activates directly), second boot stable; boot 303.007 s, reboot 161.623 s |
| RC7 live overlay + prior active RC7 | overlay applied; RC8 trial created (`current=releases/rc8`, `previous=releases/rc7`, trial current `rc8`); rollback returned `rc7`, wrote rejected-once marker for `rc8`, refreshed `runtime-ready` to `releases/rc7`; reboot stayed on `rc7` and preserved rejection; boot 385.435 s, reboot 211.195 s |
| RC4 fallback + prior active RC4 | same trial/rollback/rejected-once/no-retry path fallback to `releases/rc4`; `runtime-ready` refreshed; reboot stayed on `rc4`; boot 387.343 s, reboot 210.905 s |

No physical trial, slot switch, MCU link or bootloader was touched. The
expected-offline-printer trial-commit path, real-error rollback, and
busy/unknown defer gates remain verified by the Phase 3M.1 tests in the suite
(`test_phase3m1_safety.HealthSemanticsTests`); no live printer was attached.

## 7. Isolated ARM64 services/API/UI feasibility

Harness: `revival/tools/phase3n_rc8_service_lab.py`; evidence:
[service-lab.json](../artifacts/phase3n/service-lab.json). A loopback-only
network namespace (`unshare -n`, `lo` only) ran the stock ARM64
`/usr/bin/klipper_mcu -r`, pinned Klipper v0.14.0+c9559fa and Moonraker
v0.11.0+985c1d0 from the staged final RC8 release, against a synthetic
minimal host-MCU printer config (`virtual_sdcard`, `pause_resume`,
`display_status`; no heaters/steppers/GPIO). Results:

- `klippy_state=ready`, `klippy_connected=true`, no failed components; all
  three processes alive.
- `POST /printer/print/start` moved real Klipper print state through
  **printing → paused → printing → cancelled** using Moonraker pause/resume/
  cancel endpoints and a local simulated G-code stream.
- `/server/history/list_objs` returned `{count: 0, jobs: []}` (stock alias and
  full-window count loaded); `/server/history/list` matched; `/server/history/totals`
  returned totals. `/server/webcams/list` returned `[]`. `/server/files/list`
  listed the local fixture file.
- All request/response traffic was loopback-only; the namespace had no
  external interface. Moonraker's announcements component still attempted DNS
  for its subscription feeds; all such attempts failed with
  `Name or service not known`, and no external connection succeeded.
- Not exercised: vendor Django/nginx/Qt UI browser flows, four-instance
  multi-printer service stack, F103 64 KiB Generate/Export in the original UI,
  physical camera/SLR/LIDA/AI hardware, real OTA/TLS network probes, health
  supervisor with full builder/proxy/printer services. Existing Phase 3J/K/L
  live/fixture evidence and the 247-test suite remain the evidence for those
  paths and their explicit limitations.

## 8. Package and slot effects

Authoritative manifests: [rc8-swu-manifest.json](../artifacts/phase3n/rc8-swu-manifest.json),
[rc8-swu-minimal-manifest.json](../artifacts/phase3n/rc8-swu-minimal-manifest.json),
[rc8-img-manifest.json](../artifacts/phase3n/rc8-img-manifest.json),
[rc8-slot-effects.json](../artifacts/phase3n/rc8-slot-effects.json).

- **Stock USB SWU (full and minimal):** writes the inactive slot and switches
  to it; from boot A it targets slot B (`rootfsB/mmcblk0p8`), preserving slot
  A; from boot B it targets slot A (`rootfsA/mmcblk0p7`), overwriting prior
  slot-A contents with **no automatic boot-slot fallback**. Full includes
  official U-Boot; minimal omits U-Boot only, never the slot switch. The
  shared overlay requires the version-aware migration above.
- **PhoenixSuit IMG:** standalone factory/recovery image; overwrites both
  `boot.fex`/`rootfs.fex` slots and boots A (`mmcblk0p7`); not rollback
  preserving, no automatic fallback, does not retain legacy V1.11.04.
- **Rollback contract:** one previous project runtime release via
  `current`/`previous` on shared UDISK plus the untouched alternate slot, not
  legacy V1.11.04. Manual USB/recovery paths remain functional; online OTA
  isolation is enabled; no qualified automatic recovery policy is shipped.

## 9. Historical RC7 reconciliation

- Preserved RC7 private bundle rechecked: **14/14 SHA256SUMS OK**; historical
  packages were not overwritten and defective historical RC7 packages were not
  reused.
- RC7 packaged overlay payload and the Phase 3K live managed manifest are both
  accepted **18/18** by the RC8 overlay manifest after the known-shadow repair.
  RC7's old runtime layout and its live hashes (including
  `Phase3J live runtime_boot=be15e34c…`, `health_supervisor=e9f718c7…`,
  `RC7 runtime_boot=3388f195…`) are recorded in
  [rc7-reconciliation.json](../artifacts/phase3n/rc7-reconciliation.json).
- The live device was not contacted or changed in Phase 3N; its last
  read-only snapshot remains the Phase 3L record.

## 10. Explicit limitations / blockers

- **Physical checks are not PASS.** No USB install, cold boot, procd PID 1,
  MCU/USB/GPIO/PWM/serial/ADC behavior, heating/motion/calibration/print,
  camera/SLR, multi-MCU, batch printing, factory reset, FEL recovery, real TLS
  or OTA network probe was performed.
- **CAM-006/007/008 remain blocked/FAIL**: AI failure detection, stock
  SLR/gphoto motion/capture, LIDA first-layer/flow; vendor plugins and
  `/dev/ttyLaser` are absent, and the unsafe stock hooks are not enabled.
  Standard local camera/timelapse paths are preserved; hardware is untested.
- **External cloud reporting disabled**; Moonraker's stock announcement feed
  is outside the OTA guard and attempts DNS in the lab; the loopback network
  namespace prevented egress. This should be reviewed by the owner before
  connecting the device to a network with internet access.
- Automatic power-loss recovery policy is **not shipped or qualified**;
  default-disabled implementation remains.
- Only one simulated host-MCU Klipper/Moonraker instance was run in the service
  lab; four physical slots, four MCUs and original vendor UI browser flows are
  not verified on this final image.
- Vendor/LIDA/SLR/camera and other hardware-specific features remain blocked
  or untested; V3 SE/KE, lasers and small-flash policy remain unchanged.
- No rootfs/package code outside the offline candidate was fixed beyond the
  two packaging defects found in rehearsal (overlay known-shadow coverage and
  rollback `runtime-ready` refresh). No claim of 100% original parity is made.

## 11. Staged owner-approved physical acceptance plan (Phase 3N-B)

This plan is **not authorization**. Each step requires explicit owner approval,
verified backups, an idle device and exact artifact identity; stop on any
unexpected failure and preserve logs/backups.

1. **Backups and recovery readiness:** verify the existing encrypted backups
   and stock recovery resources; confirm FEL/PC recovery availability; record
   current slot/runtime/overlay/user-data hashes. Do not start without a
   recovery path.
2. **Read-only preflight:** verify idle/all known printer slots, current
   `current`/`previous` pointers, overlay ledger/backup and exact artifact
   hashes; inspect USB media identity before any write.
3. **One USB install (full SWU default; minimal only separately approved):**
   write/verify the exact RC8 full package + `config.ini`; install through the
   stock manual USB path only after approval; record target/untouched slots.
4. **Cold boot and service health:** boot, verify active slot switch, seed
   release `rc8`, overlay ledger applied with no conflicts, current trial
   commits with consecutive healthy samples, `runtime-ready`/rejected markers
   accurate, no manual service starts, original UI/API health and stock
   resources preserved.
5. **Core printer acceptance:** verify MCU identity and ordinary idle/print/
   pause/resume/cancel, file upload/history/totaltime and touch_status on the
   owner's actual hardware; no automatic printer/bootloader reflash.
6. **Equipment-dependent gates:** camera/timelapse, registered absent-printer
   behavior, multi-printer/multi-MCU routing and batch operations only with
   appropriate hardware and separate permission; otherwise record as untested.
7. **Recovery qualification (separate):** model-specific automatic recovery
   policy remains disabled until owner safety review and supervised physical
   power-loss/material-break tests; no fabricated policy from mocks.
8. **Destructive recovery (separate):** factory reset/reseed and PC/FEL IMG
   burn/restore are separate owner approvals using verified backups; they are
   not part of normal acceptance.
9. **Release decision:** owner reviews physical results and exact candidate
   hashes; final release/public distribution remains a separate decision and
   keeps private vendor-containing artifacts private pending licensing review.

**Stop state:** no device contact, USB write, flash, reboot, cloud enablement,
automatic recovery enablement or public release occurred. The RC8 private
bundle and this report are ready for owner review before Phase 3N-B.
