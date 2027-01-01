# RC8 acceptance checklist — draft gates (not approval)

> **RC10 / Phase 3Q update (2027-01-01):** this RC8 checklist is retained for
> history only. The current private RC10 candidate and its owner gates are in
> [RC10_ACCEPTANCE_AND_RECOVERY_GUIDE.md](RC10_ACCEPTANCE_AND_RECOVERY_GUIDE.md)
> and [PHASE3Q_RC10_CONSOLIDATION_REPORT.md](PHASE3Q_RC10_CONSOLIDATION_REPORT.md).
> RC10 is an offline GO for owner review and separately approved physical
> validation only; it is not installed/flashed and does not authorize physical
> use. RC9 live remains NO-GO.

Checked boxes below are limited to the offline evidence linked in Phase 3N
(or named historical phase). Physical gates and final release remain unchecked
and require separate owner approval.

**Phase 3L audit (2026-12-28):** audit executed and published in
[PHASE3L_AUDIT_REPORT.md](PHASE3L_AUDIT_REPORT.md); 113-row matrix at
`artifacts/phase3l/feature-parity-matrix.csv`. **NOT APPROVED FOR RC8.**
Confirmed open P1 findings: power-loss resume missing (PRINT-011), M600/
SWAP_RESUME material-break path missing (PRINT-006/010/017), health/trial
rollback with expected offline registered printer (MULTI-009), and no rebuilt
candidate package (SYSTEM-020). P2 findings include missing LIDA/SLR/cloud
lifecycle hooks, live Qt adapter drift for F103 64 KiB, and V3 SE/KE
unsupported (`prtouch_v2`/`z_compensate`). These require owner review and
remediation before RC8 packaging.

**Phase 3M offline implementation (2026-12-29):** P1 offline code scope
implemented in `revival/tools/phase3m_klipper_compat.py`,
`phase3m_klipper_sitecustomize.py`, `phase3m_compat_hotfix.py`, health
supervisor and touch_status parser; 19 new tests and 212+24 suite tests pass.
No live deployment or RC8 packaging. Physical power-loss/material-break/print/
thermal/calibration/camera/multi-MCU tests, live adapter deployment and RC8
packaging remain owner gates. See
[PHASE3M_P1_RESTORATION_AND_DRIFT_FIX_REPORT.md](PHASE3M_P1_RESTORATION_AND_DRIFT_FIX_REPORT.md).

**Phase 3M.1 safety review (2026-12-29):** Phase 3M power-loss prototype was
unsafe and has been replaced by a policy-gated transactional implementation
(default-disabled automatic recovery). Offline tests: 221 tools tests OK
(skipped=1), 24 proxy OK, 28 new safety tests, 49 catalog loads OK. No live
deployment/physical tests/RC8 packaging. Health now requires Klipper compat
status for active rootfs runtime (old fallback exempt); missing/partial compat
blocks healthy/trial. See
[PHASE3M1_SAFETY_INTEGRATION_REVIEW.md](PHASE3M1_SAFETY_INTEGRATION_REVIEW.md).
Physical acceptance requires separate approval and the §8 protocol.

**Phase 3M.2 local feature parity (2026-12-29):** local lifecycle/diagnostic
event bridge, bounded per-slot spool and mock-only transport, stock
`extras.tool`/`compress_key701` compatibility, Moonraker
`/server/history/list_objs`/full-window count and derived per-slot
`printerN_totaltime`, recursive config include-closure checkpoint identity, and
a fix for Moonraker `saveFramesZip` `NameError` are implemented and tested
offline. Offline tests: 240 tools tests OK (skipped=1), 24 proxy OK, 19 new
Phase 3M.2 tests, 49 catalog loads OK. Camera/SLR/LIDA motion/AI and external
cloud reporting remain unavailable/blocked or disabled; no live/device/network/
camera/physical action or RC8 packaging occurred. See
[PHASE3M2_LOCAL_FEATURE_PARITY_REPORT.md](PHASE3M2_LOCAL_FEATURE_PARITY_REPORT.md).

**Phase 3N RC8 private candidate (2026-12-30, offline only):** private RC8
`1.0.6.54.28` built, audited and rehearsed in disposable ARM64 chroots; **NOT
released, installed or flashed**. Rootfs/SWUs/IMG/release plus manifests and
SHA256SUMS are in `H:\Ai projects\SonicPad\artifacts\phase3c\private\rc8`.
Offline checks: 247 tools tests OK (skipped=1), 24 proxy OK, 49/49 real
Klipper catalog OK; audit ok; release scan 0 unresolved; 6/6 overlay and 3/3
runtime rehearsal cases OK; loopback-only Klipper/Moonraker service lab ready
with simulated print pause/resume/cancel. The repaired live RC7 device was
not contacted. See
[PHASE3N_RC8_CANDIDATE_REPORT.md](PHASE3N_RC8_CANDIDATE_REPORT.md) and
`artifacts/phase3n/`. **Next owner-gated milestone (Phase 3N-B):** review the
exact candidate, then approve and execute the physical acceptance protocol
with explicit per-step approval. Physical gates below remain unchecked.

**Phase 3N-B RC8 post-flash acceptance audit (2026-12-30/31 UTC, read-only):
NO-GO.** RC8 rootfs is active on **slot A** (`root=/dev/mmcblk0p7`,
`bootA`/`rootfsA`, `swu_version=1.0.6.54.28`), but the RC8 runtime trial was
rejected and rolled back to `releases/rc7`; the RC8 overlay migration never
ran (upper RC7 manifest `9d165457…` shadows lower RC8 manifest `866b3c71…`;
ledger still RC7 `applied`, `changed=0`); effective compatibility/init files
are stale upper copies; all four Moonraker instances and
Klipper/builder/routing-proxy are down; health is `healthy=false` with
`unknown_slots=[2]`, failure streak 107→437, `trial_result=restart_pending`;
history APIs are unreachable; original UI APIs return HTTP 502 via nginx.
15-minute monitor (31 samples, `23:14:01Z–23:29:01Z`) showed 0/31 rc8 active,
0/31 healthy, 0/31 Moonraker ports up, 31/31 `restart_pending`. **Do not repeat
flashing or restart services without owner approval; owner-authorized recovery
and corrective release are required.** See
[PHASE3N_B_RC8_POST_FLASH_ACCEPTANCE.md](PHASE3N_B_RC8_POST_FLASH_ACCEPTANCE.md)
and `artifacts/phase3n-b/`.

**Phase 3N-C RC8 live recovery (2026-12-31 UTC): PARTIAL RECOVERY / RC8
runtime not activated.** The old upper bootstrap (`9d165457…`), payload,
stale ledger and two helper shadows were repaired transactionally from
immutable `/rom` (`866b3c71…`): **17 changes**, backup/rollback verified,
second apply idempotent, fixed migrator/service-control/printer-state
installed. Stale `/tmp/klippy_uds2` was removed; `service_control.py restart
--recover-stopped` restored Klipper slot 2, four Moonraker instances,
builder and routing proxy on **rc7** and cleared `restart_pending` honestly.
UI/nginx 200, original multi-machine API 200, history API/DBs 5/5/0/0,
OTA isolation and builder local health OK. **RC8 activation was not
attempted** because the physical CH341 USB MCU adapter disconnected
(`/dev/serial/by-id/usb_serial_2` absent; Klipper `Unable to connect`);
health correctly reports `healthy=false`, `expected_offline_slots=[2]`,
`infrastructure_ok=true`, `trial_result=null`, no pending/trial. Slot B
SHA-256 and 281-file user-data checksums unchanged; no reflash/SWU/bootenv/
partition/MCU flash. Offline: **258 tools tests OK (skipped=1), 24 proxy OK,
49/49 catalog OK, 11 new Phase 3N-C tests, 15/15 layered overlay rehearsal
checks, live-repair chroot rehearsal ok**. See
[PHASE3N_C_RC8_RECOVERY_REPORT.md](PHASE3N_C_RC8_RECOVERY_REPORT.md) and
`artifacts/phase3n-c/`. **Next owner action:** reconnect the USB MCU adapter,
then run audited RC8 activation with the 180 s trial window; do not reflash
or reinstall the defective historical package.

**Phase 3N-C continuation (2026-12-31 UTC, after USB MCU reconnect):
RC8 activated and committed; MCU/compat validated; stability revalidated.**
`usb_serial_2 -> ttyUSB1` re-enumerated; Klipper became `ready` and slot 2
`standby` with heater targets 0. Health was started detached with
`--trial-timeout 180`; the audited `activate --version rc8` transaction
completed (`previous=releases/rc7`) and trial committed at `05:46:52Z`
(`current=releases/rc8`, health true, failure_streak 0, compat
`expected=true/ok=true`, all trial/rejection/pending markers absent). Native
procd health was restored at 05:47Z; `runtime-ready` was atomically refreshed
to `release=releases/rc8`. Final validation: four Moonraker ports 200;
Klipper `ready` with MCU 155 commands/1024 moves; Klipper compat patches
gcode_move/pause_resume/virtual_sdcard and commands M600/SWAP_RESUME
registered; Phase 3M.2 bridge and Moonraker phase3m2/machine compat loaded;
UI/backend 200; OTA isolation/builder local health OK; history rows
5/5/0/0; overlay manifest `866b3c71…` applied; slot B SHA-256 unchanged
`8f39f97d…`; printer configs/G-code unchanged. **Stability:** window1
(31 samples, 05:57–06:12Z) had one unexplained ~12 s slot-2 Klipper/Moonraker
restart at 06:11:40Z that self-recovered; strict window1=false despite
current/health/compat remaining green. Window2 (31 samples, 06:29–06:44Z)
passed **all 18 strict checks** with no recurrence. Offline suite now
**259 tools tests OK (skipped=1), 24 proxy OK, 49/49 catalog OK**. No
reflash/SWU/bootenv/partition/MCU flash/heating/movement; final physical
printing acceptance remains owner-gated. See
[PHASE3N_C_RC8_ACTIVATION_AND_STABILITY_REPORT.md](PHASE3N_C_RC8_ACTIVATION_AND_STABILITY_REPORT.md).

**Phase 3O RC9 consolidation (2026-12-31 UTC, offline only): PRIVATE RC9
CANDIDATE BUILT AND VERIFIED.** Version `1.0.6.54.29` / `rc9`
(`1.0.6.54.29-rc9`) built from baseline `26d4e34` and official `1.0.6.54.20`
rootfs/runtime with all proven Phase 3I/J/K/M/M.1/M.2/N-C fixes embedded.
Owner reports successful real printing and successful reboot on repaired RC8
(owner confirmation, not fully instrumented acceptance); original RC8 remains
defective historical and is not reinstalled. Private bundle
`H:\Ai projects\SonicPad\artifacts\phase3c\private\rc9` (outside Git) contains
full/minimal SWUs + matching config.ini, standalone PhoenixSuit IMG, rootfs,
release seed and `SHA256SUMS`: rootfs `b4af7691…`, release `efd24f81…`, full
SWU `1d14e831…`, minimal SWU `4b7790f6…`, IMG `91f03630…`. Offline: **263
tools tests OK (skipped=1), 24 proxy OK, 49/49 catalog OK, 4 new RC9 tests**;
final audit **ok** (20 rootfs check groups); release scan **0 unresolved**;
stock `swupdate --check` passed both SWUs; IMG 41 entries / 8 V-checksums /
2 env CRCs / 26 immutable segments; **6/6 overlay cases, 15/15 trusted-lower
checks, repaired-RC8→RC9 OK (5 changes), 4/4 runtime cases (factory, RC7, RC4,
RC8 fallback) and isolated four-Moonraker/Klipper lab OK**. Rehearsals caught
and fixed missing RC8 generated shadow hashes. No physical RC9 install, flash
or release occurred. See
[PHASE3O_RC9_CONSOLIDATION_REPORT.md](PHASE3O_RC9_CONSOLIDATION_REPORT.md),
[PHASE3O_RC9_ACCEPTANCE_AND_RECOVERY_GUIDE.md](PHASE3O_RC9_ACCEPTANCE_AND_RECOVERY_GUIDE.md)
and `artifacts/phase3o/`.

## A. Audit and engineering
- [x] Stock feature inventory complete with UI/API/native reverse crosswalk, coverage counts, every unsupported/disabled behavior explicitly documented. **Executed in Phase 3L** — 113 rows, 100% mapping coverage for the 130 routes/142 methods/119 endpoint-events/123 Cython modules/7 QML methods/42 init scripts/230 stock-only Klipper symbols; mapping is heuristic and not behavioral test coverage. See report §3–§4 and evidence index.
- [ ] Review each P0/P1 blocker with owner; no unresolved safety, recovery, core boot or printing regressions. **Owner review pending** — see PHASE3L findings F-01..F-06, especially PRINT-011, PRINT-017, MULTI-009 and SYSTEM-020. Do not implement until approved.
- [ ] Investigate and disposition every P2/P3 and stock feature gap; record any scope exceptions explicitly with owner.
- [x] Confirm latest repaired RC7 source and live signatures, incorporate all fixes including 9020557, 7f9d22f, 448ff928 or verified successors into a reproducible candidate. **Offline candidate only:** RC8 built from `b0eae4a` + Phase 3N changes; packages current Qt adapter `01f2075b…`; live Phase 3K and RC7 packaged overlay hashes accepted 18/18; live device unchanged (SYSTEM-019/020 PARTIAL).
- [x] Approved remediation and full offline regression suite with real component tests, negative paths, direct init execution and realistic overlay/rollback rehearsal. Recreate missing test fixtures; document exclusions. **Offline only:** 247 tools tests OK (skipped=1), 24 proxy OK, 49/49 real Klipper catalog OK, 7 new Phase 3N tests; overlay/runtime chroot rehearsals and isolated ARM64 service lab passed; fixture/limitations documented in Phase 3N report.
- [ ] Original UI preserved; complete stock feature matrix revalidated, including onboarding, firmware tools, multi-printer, printing, calibration, cameras, data, system and recovery. **Static matrix packed/audited in RC8; original vendor UI browser flow and physical hardware checks remain owner gates.**

Phase 3L baseline evidence (not a release pass): 193 tools tests OK
(skipped=1), 24 routing-proxy tests OK, real pinned Klipper loader 49/49 ready
or migrated catalog configs OK; live read-only snapshot reported rc7 active,
overlay applied, health true, one registered slot2 on USB2/7126. Phase 3N
offline candidate elevated the regression baseline to 247 tools tests OK
(skipped=1), 24 proxy OK, 49/49 catalog OK. Physical printing, heating,
motion, cables, cameras, multi-MCU, batch printing, power loss, factory reset
and recovery remain owner-gated and untested.

## B. Package and offline acceptance (future approval)
- [x] Versioned release manifest, pinned runtime/source/MCU toolchains, all audited hotfixes, clean seed and full managed overlay hashes; no private data. **Offline evidence:** RC8 rootfs/tree/release/SWU/IMG manifests, build-inputs/source-hashes, audit and release scan 0 unresolved; private vendor files remain outside Git.
- [x] Produce full USB SWU + matching config.ini, conditional minimal SWU, PC/FEL PhoenixSuit IMAGEWTY IMG (both rootfs slots); verify SHA-256, stock validation, config manifest roundtrip, immutable payloads, env CRC, V checksums, partition capacity, payload identity. **Offline evidence:** both SWUs passed stock `swupdate --check`; IMG audit verified 8 V-checksums, 2 env CRCs, 26 immutable segments, both rootfs payloads, 46,350,336 B headroom. Physical burn/install remains unchecked.
- [x] Rehearse installations on disposable copies for stock clean state, prior RC6/RC7, stale/shared overlay, failed activation, interrupted migration, actual native init invocation and runtime fallback. Prove no other user files altered. **Offline evidence:** 6/6 overlay cases, 3/3 runtime cases (clean/rc7/rc4), actual `/etc/init.d/sonicpad-runtime start` dispatch, unknown-hash conflict fail-closed, rollback/rejected-once/no-retry, user/legacy sentinels unchanged; existing interrupted-transaction tests pass.
- [x] State exact slot effects, no automatic A/B fallback, IMG overwrites both slots; preserve stock recovery and encrypted backups. Do not reinstall defective historical RC7 package. **Offline evidence:** `rc8-slot-effects.json` and manifests; historical RC7 bundle rechecked 14/14 and untouched; no physical slot write.

## C. Physical gates (separate owner approval per destructive operation)
- [ ] Verify device idle/all slots known, current data backup needed and verified, recovery resources and FEL entry, exact approved artifact/USB identity/hash. No blind flashing.
- [ ] One USB install, cold boot all services, correct runtime trial commit, no manual starts, accurate offline/online state, no overlay conflicts, positive/negative API and original UI workflows.
- [ ] Owner-operated supervised printer tests as needed: actual MCU firmware identity, safety checks, temperature/motion/calibration and test print, no automatic printer reflashing; test fresh registration and disconnect/reconnect.
- [ ] Physical multi-MCU routing and actual batch operations only with appropriate hardware and separate permission; otherwise explicit limitation.
- [ ] Camera, sensor, cloud and other hardware-dependent features tested on supported equipment, or clearly documented as untested with owner disposition.
- [ ] Separately approved factory reset/reseed/OTA persistence and data expectations; separately approved PC/FEL burn and recovery test. Preserve backups before destructive operations. Stop on unexpected hardware/flash failure.
- [ ] Stable soak and owner acceptance with evidence; independent stock-to-RC8 USB path remains unverified until demonstrated from actual stock rather than a legacy/revival device.

## D. Release
- [ ] Reconcile final proofs with exact artifact hashes, publish compatibility and restrictions honestly. No public release or merge without owner approval; keep raw vendor-containing artifacts private pending distribution/licensing review.

**Phase 3O stop state:** verified private RC9 firmware is ready for owner
review and separately approved installation; all Section C physical gates and
the Section D release decision remain unchecked for RC9. No physical RC9
install, USB media write, partition/bootenv change, MCU flash, reboot, cloud
enablement, automatic recovery enablement or public release occurred in Phase
3O. The owner's RC8 print/reboot confirmations are recorded as owner reports,
not as RC9 or fully instrumented acceptance. The unexplained RC8 slot-2
restart remains unresolved; no RC9 physical stability claim is made.
