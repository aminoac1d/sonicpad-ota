# RC9 stable acceptance checklist

**Candidate:** `1.0.6.54.29` / `rc9` / `1.0.6.54.29-rc9`
**Audit baseline:** Phase 3P at `f1519e1a7787d7fd06bab65ec4903a4d7e8b2388`
**Current status (2027-01-01 UTC):** **NO-GO for stable release**

The owner's USB installation is confirmed as an RC9 rootfs on slot B, but the device is
effectively running the **RC8 fallback runtime**. The RC9 health trial recorded zero
eligible healthy samples and rolled back at `2026-12-31T12:18:30Z`. The configured printer
is currently `paused`/`klippy_shutdown` because the CH341 USB MCU adapter disconnected at
~`18:54:03Z`; the MCU is absent. See
[PHASE3P_RC9_FINAL_FEATURE_AUDIT_REPORT.md](PHASE3P_RC9_FINAL_FEATURE_AUDIT_REPORT.md)
and `artifacts/phase3p/`.

The historical [RC8 acceptance checklist](RC8_ACCEPTANCE_CHECKLIST.md) is preserved.
Do not treat an RC9 rootfs/version string, an owner-reported print, or a historical RC8
check as RC9 stable acceptance.

## A. Identity and installation (must be rechecked after any fix)

- [ ] Candidate checksums match the private `SHA256SUMS`; full/minimal SWU `config.ini`
      pairing is correct; historical defective RC8 packages are not reused.
- [ ] Active partition, bootenv and kernel root are recorded; the installed rootfs and ROM
      release identify the expected RC9 candidate.
- [ ] `current` and `previous` release pointers, `runtime-ready`, and all
      trial/pending/restart/rejection markers are recorded. A rejection marker for the
      candidate is a failure, not a pass.
- [ ] Klipper, all Moonraker instances, builder and proxy `/proc/<pid>/exe` resolve to the
      **expected active runtime**, not the rootfs seed or an older release.
- [ ] `health.current`, backend machine version and UI-visible version agree with the
      effective runtime and installed rootfs; any fallback is surfaced to the owner.
- [ ] Overlay manifest, trusted lower, ledger and managed-file/helper hashes match the
      candidate; raw fallback slot status is recorded separately from shared overlay.

## B. Services, printer and data

- [ ] Native procd services and all four Moonraker ports are up with the expected
      configured/unconfigured/offline identities.
- [ ] Configured printer Klipper state is `ready`; MCU serial binding and compatibility
      status are verified; any real MCU/USB error is distinguished from expected offline.
- [ ] Builder and routing proxy health are OK; OTA isolation is enabled; TLS/local-only
      posture is recorded without contacting cloud.
- [ ] UI, original backend and multi-machine/status/history GETs return correct contract
      data; no raw personal data is published.
- [ ] Printer config, calibration, G-code and history preservation is compared with
      verified backups; storage and temperatures are within safe margins.
- [ ] A 15-minute read-only stability window records no new unplanned service restart,
      Klipper communication loss, thermal error or unexpected health failure.

## C. Required regression acceptance (after separately approved fixes)

- [ ] **Wi-Fi upload / OrcaSlicer (PRINT-002/020, FILES-008):** confirm exact client
      host/type/port/action. Upload-only must not start. Upload+print must start exactly once
      on the selected slot, or return a visible error with effective slot; wrong-slot,
      busy/paused and start failure are tested.
- [ ] **Sprite extruder selection (UI-012, CAL-006/007):** DIY/Sprite Extruder/MK8 selection
      persists the selected rotation distance/gear ratio, reads back after reopen and
      reboot, is isolated per slot, and does not change live extruder/calibration outside
      approved test setup.
- [ ] **Inserted pause/Resume (PRINT-021, PRINT-003):** real or isolated supported test of
      M25 pause + touchscreen Resume continues once at the correct position; standard
      PAUSE/RESUME, M600/SWAP_RESUME, runout, cancel, repeat resume and error propagation
      are tested. Never force continuation or bypass thermal/interlock checks.
- [ ] **MCU disconnect/recovery (PRINT-015/022, SAFETY-003):** safe heaters-off/Klipper
      shutdown is observed; recovery requires owner hardware action and explicit decision.
      Automatic power-loss/MCU-loss resume remains disabled.

## D. Physical acceptance (separate approvals)

- [ ] Owner-approved cold boot and reboot with effective RC9 runtime; identity and
      stability verified after reboot.
- [ ] Owner-assisted supervised real print with OrcaSlicer upload path, pause/Resume and
      cancel; recorded as RC9-runtime evidence only if identity is RC9 throughout.
- [ ] Material runout/swap and M600/SWAP_RESUME physical test (pending; not implied by M25
      lab success).
- [ ] Factory reset, minimal SWU, clean stock-to-RC9 and PhoenixSuit/FEL recovery: separate
      destructive approvals after verified backups and recovery rehearsal.

## E. Known optional / disabled / unsupported scope

- [ ] CAM-006/007/008 AI/cloud/SLR/LIDA remain explicit gaps until positive hardware/vendor
      evidence; external cloud reporting stays disabled.
- [ ] LASER remains disabled (`SAFETY-005`); V3 SE/KE `prtouch_v2` remains unsupported
      (`CAL-009`); small-flash/board eligibility follows Phase 3M.1.
- [ ] Power-loss recovery remains shipped disabled; no automatic post-shutdown resume.
- [ ] Stock omissions are distinguished from RC9 regressions in the parity matrix.

## F. Stop / release rule

Do not label RC9 stable, publish a public release, or resume the stuck job while any P0
runtime-identity item or the owner MCU/recovery gate is unresolved. A new candidate is
justified by SYSTEM-021 and the three owner regressions; it must be separately approved,
built, audited and physically accepted. This Phase 3P audit made no fixes and no live
device changes.
