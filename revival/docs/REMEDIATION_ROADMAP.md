# Phase 3L/3M/3M.1/3M.2/3N/3O/3P/3Q remediation roadmap — RC10 private candidate offline; RC9 live NO-GO

Audit milestone: 2026-12-28. Phase 3M offline implementation: 2026-12-29.
Phase 3M.1 safety/integration review: 2026-12-29 (offline only).
Phase 3M.2 local feature parity: 2026-12-29 (offline only).
Phase 3N RC8 private acceptance candidate: 2026-12-30 (offline only).
Phase 3N-B RC8 post-flash acceptance audit: 2026-12-30/31 UTC (read-only;
**NO-GO**).
Phase 3N-C RC8 live recovery: 2026-12-31 UTC (overlay/restart repaired;
**rc7 services restored, RC8 activation not attempted due missing USB MCU**).
Phase 3N-C continuation: 2026-12-31 UTC (USB MCU reconnected; **RC8 activated
and committed**; MCU/compat validated; window1 one transient slot-2 restart,
window2 clean 15-minute stability; no reflash).
Phase 3O RC9 consolidation: 2026-12-31 UTC (offline only; **private RC9
1.0.6.54.29-rc9 built, audited, rehearsed and ready for owner-approved
installation; not flashed**).
Phase 3P RC9 final feature audit: 2027-01-01 UTC (read-only live audit,
15-minute stability window, isolated M25 lab, parity/wiring reconciliation).
Phase 3Q RC10 corrective consolidation: 2027-01-01 UTC (offline only; **private
RC10 `1.0.6.54.30-rc10` built, audited and rehearsed; no install/flash/live
contact**). RC10 addresses the boot/identity lifecycle and three owner-reported
regressions plus feasible offline compatibility/UI/status corrections. 120
rows reviewed: 13 fixed_offline, 44 retested_offline; remaining hardware/vendor/
safety gates explicit. **Private RC10 is offline GO for owner review and
separately approved physical validation only; RC9 live remains NO-GO.**
See [PHASE3Q_RC10_CONSOLIDATION_REPORT.md](PHASE3Q_RC10_CONSOLIDATION_REPORT.md),
[RC10_ACCEPTANCE_AND_RECOVERY_GUIDE.md](RC10_ACCEPTANCE_AND_RECOVERY_GUIDE.md)
and `artifacts/phase3q/`.
**Owner-installed RC9 rootfs is on slot B but the effective runtime is RC8
fallback after a boot-time trial rollback; stable release is NO-GO.** The
configured printer is paused/klippy_shutdown with the CH341 USB MCU absent.
Three owner regressions (OrcaSlicer Wi-Fi auto-start, Sprite extruder
persistence, M25 inserted pause/Resume) have confirmed causes. No fixes,
build, flash, restart or POST were performed. See
[PHASE3P_RC9_FINAL_FEATURE_AUDIT_REPORT.md](PHASE3P_RC9_FINAL_FEATURE_AUDIT_REPORT.md),
[RC9_ACCEPTANCE_CHECKLIST.md](RC9_ACCEPTANCE_CHECKLIST.md),
[PHASE3P_RC9_REMEDIATION_ROADMAP.md](PHASE3P_RC9_REMEDIATION_ROADMAP.md) and
`artifacts/phase3p/`.
Sources: [PHASE3L_AUDIT_REPORT.md](PHASE3L_AUDIT_REPORT.md),
[PHASE3M_P1_RESTORATION_AND_DRIFT_FIX_REPORT.md](PHASE3M_P1_RESTORATION_AND_DRIFT_FIX_REPORT.md)
(historical; safety-corrected), [PHASE3M1_SAFETY_INTEGRATION_REVIEW.md](PHASE3M1_SAFETY_INTEGRATION_REVIEW.md),
[PHASE3M2_LOCAL_FEATURE_PARITY_REPORT.md](PHASE3M2_LOCAL_FEATURE_PARITY_REPORT.md),
[PHASE3N_RC8_CANDIDATE_REPORT.md](PHASE3N_RC8_CANDIDATE_REPORT.md),
[PHASE3N_B_RC8_POST_FLASH_ACCEPTANCE.md](PHASE3N_B_RC8_POST_FLASH_ACCEPTANCE.md),
[PHASE3N_C_RC8_RECOVERY_REPORT.md](PHASE3N_C_RC8_RECOVERY_REPORT.md),
[PHASE3N_C_RC8_ACTIVATION_AND_STABILITY_REPORT.md](PHASE3N_C_RC8_ACTIVATION_AND_STABILITY_REPORT.md),
[PHASE3O_RC9_CONSOLIDATION_REPORT.md](PHASE3O_RC9_CONSOLIDATION_REPORT.md),
[PHASE3O_RC9_ACCEPTANCE_AND_RECOVERY_GUIDE.md](PHASE3O_RC9_ACCEPTANCE_AND_RECOVERY_GUIDE.md),
[PHASE3P_RC9_FINAL_FEATURE_AUDIT_REPORT.md](PHASE3P_RC9_FINAL_FEATURE_AUDIT_REPORT.md),
[RC9_ACCEPTANCE_CHECKLIST.md](RC9_ACCEPTANCE_CHECKLIST.md),
[PHASE3P_RC9_REMEDIATION_ROADMAP.md](PHASE3P_RC9_REMEDIATION_ROADMAP.md),
`artifacts/phase3m1/`, `artifacts/phase3m2/` and `artifacts/phase3l/`.
`artifacts/phase3n/` holds the offline RC8 candidate evidence;
`artifacts/phase3n-b/` holds the read-only post-flash audit evidence;
`artifacts/phase3n-c/` holds the live recovery evidence;
`artifacts/phase3o/` holds the RC9 consolidation evidence.
`artifacts/phase3p/` holds the sanitized live audit/stability evidence,
three regression investigations, 120-row parity matrix, wiring
graph/coverage ledger and prioritized gaps. **Do not treat the installed
RC9 rootfs marker as effective RC9 runtime.**
**Phase 3N-C repaired the RC8 overlay bootstrap and restart deadlock, restored
services on rc7, and preserved slot B/user data. RC8 runtime activation is
blocked by a physical USB MCU adapter disconnect; do not reflash or force
activation until it re-enumerates.**

| Stage | Work | Exit gate |
|---|---|---|
| 3L | Stock vs repaired live RC7 audit; offline reproductions; safe live read-only evidence | **Completed**: traceable 113-row matrix, prioritized defects, uncovered workflows, explicit limitations; owner review pending |
| 3M — offline implementation (historical; superseded by 3M.1) | Initial offline work: health/trial semantics, Klipper compat, SAVE_CONFIG touch_status parsing, Qt adapter drift fix. Its power-loss resume prototype and UI material-break claim were **unsafe/incorrect and replaced in 3M.1**; 19-test count is historical. No live deployment or RC8 packaging. | Superseded |
| 3M.1 — safety/integration review (offline) | **Completed offline**: rewrote power-loss recovery as policy-gated transactional checkpoint design (default disabled); fixed failed-resume abort, full identity/manifest consistency, real G28 + model safe_z/clearance; corrected material-break UI trace and conditional exactly-once M600/SWAP_RESUME; added compat status/health trial gate; reconciled small-flash coverage. 28 new tests; 221 tools + 24 proxy tests pass; 49 catalog loads OK. No live deployment/physical tests/RC8 packaging. | **Done offline** — owner reviews [PHASE3M1_SAFETY_INTEGRATION_REVIEW.md](PHASE3M1_SAFETY_INTEGRATION_REVIEW.md); physical gates remain |
| 3M.2 — local feature parity (offline) | **Completed offline**: local-only per-slot event/diagnostic bridge for stock 601/602/603/605/606/607/701 and local-log callbacks with bounded spool and mock-only transport; stock `extras.tool`/`compress_key701` API; Moonraker `/server/history/list_objs` alias, stock full-window count and derived per-slot `printerN_totaltime`; fixed Moonraker `saveFramesZip` `NameError`; recursive config include-closure checkpoint identity. Preserved camera/SLR/LIDA vendor assets and blocked unsafe motion/AI/cloud paths. 19 new tests; 240 tools + 24 proxy tests pass; 49 catalog loads. No live/device/network/camera/physical/RC8 action. | **Done offline** — owner reviews [PHASE3M2_LOCAL_FEATURE_PARITY_REPORT.md](PHASE3M2_LOCAL_FEATURE_PARITY_REPORT.md); SLR/LIDA/cloud and physical gates remain |
| 3N-A — RC8 private acceptance candidate (offline) | **Completed offline**: consolidated audited Phase 3I/J/K/M/M.1/M.2 into versioned RC8 `1.0.6.54.28-rc8`; fixed missing RC7/Phase3J live overlay known-shadow hashes and rollback `runtime-ready` refresh; built rootfs/release/full+minimal SWUs/IMG with manifests and private SHA256SUMS; audit ok, scan 0 unresolved; 247 tools + 24 proxy + 49/49 catalog tests; 6/6 overlay and 3/3 runtime chroot rehearsals; loopback-only ARM64 Klipper/Moonraker simulated print pause/resume/cancel. No device/USB/flash/cloud/recovery-policy action. | **Done offline** — owner reviews [PHASE3N_RC8_CANDIDATE_REPORT.md](PHASE3N_RC8_CANDIDATE_REPORT.md); physical acceptance (3N-B) remains **NOT approved** |
| 3N-B — owner-approved physical acceptance | RC8 SWU was installed/booted on slot A, but the post-flash acceptance audit returned **NO-GO** (runtime rolled back to rc7, overlay not migrated, services down). Recovery/corrective phase requires separate owner approval. | Stop on unexpected failure; no retry, recovery, release or further physical action without owner approval |
| 3N-B — RC8 post-flash acceptance audit (read-only) | **Audited and NO-GO**: active slot A has RC8 rootfs, but rc8 runtime trial rejected/rolled back to rc7; RC8 overlay manifest shadowed by old upper RC7 manifest; effective compat/init stale; all Moonraker/Klipper/builder/proxy down; health unhealthy with restart_pending; history/UI APIs unavailable; 15-minute monitor showed persistent failure | **Owner-authorized recovery and corrected overlay/restart fix required**; do not retry flash or restart services without approval |
| 3N-C — RC8 live recovery and durable bootstrap/restart correction | **Completed source fixes and live repair**: trusted `/rom` bootstrap/payload/helper reconciliation (17 changes), stale-UDS-safe stop/start and bounded proven-stopped recovery, idempotent ledger, tests, layered overlay rehearsal 15/15; services/UI/history/OTA restored; slot B/user data preserved. | **RC8 activation + MCU validation completed in continuation** |
| 3N-C continuation — RC8 activation and stability | **RC8 activated/committed at 05:46:52Z** with 180 s trial window; MCU `usb_serial_2` ready, Klipper/Moonraker compat loaded, 4 ports/UI/OTA/builder/history OK; slot B `8f39f97d…` unchanged; source adds atomic `runtime-ready` refresh on commit. Stability: window1 (31 samples) one unexplained ~12 s slot-2 restart at 06:11:40Z, self-recovered; **window2 (31 samples) all 18 strict checks passed, no recurrence**; 259 tools tests/24 proxy/49 catalog OK | RC8 operational; physical printing/calibration/cameras/multi-MCU/factory-reset/FEL acceptance and the full Section C protocol remain owner-gated; watch the single slot-2 restart; fresh version only after owner review |
| 3O — RC9 consolidation (offline) | **Private RC9 1.0.6.54.29-rc9 built and verified**: embedded all Phase 3I/J/K/M/M.1/M.2/N-C fixes; added accepted RC8 shadows after repaired-RC8 upgrade rehearsal; full/minimal SWU + config.ini and PhoenixSuit IMG; audit ok (20 rootfs groups), stock `swupdate --check` OK, release scan 0 unresolved; 263 tools/24 proxy/49 catalog tests; overlay 6/6, trusted-lower 15/15, repaired-RC8→RC9 OK, runtime 4/4 (factory/RC7/RC4/RC8), isolated four-Moonraker+Klipper lab OK. Owner reports successful RC8 real print and reboot (not instrumented acceptance). | **Private packages ready for owner review and separately approved installation**; no physical RC9 install/flash or release; full physical acceptance, factory-reset/FEL and vendor UI/builder lab remain gated |
| 3P — RC9 final feature audit (read-only/lab) | **NO-GO for stable RC9 runtime.** Live: RC9 rootfs on slot B, but runtime trial rolled back to RC8 at 12:18:30Z (`trial_healthy_samples=0`) and rejection marker blocks retry; completed print ran on RC8 fallback. Configured printer is paused/klippy_shutdown with CH341 USB MCU absent since ~18:54:03Z. Three regressions have confirmed causes: port-80->slot1 upload routing/shared root/silent start failure; missing stock Klipper extruder endpoints + stale UI value; M25 pause leaves `pause_resume.is_paused=false` so touchscreen Resume aborts. 120-row matrix (113 IDs preserved + 7 new), wiring graph 722 nodes/2,367 edges, isolated real-module lab, 15-min stability. | **Audit complete; no fixes/build/flash/restart/POST.** Owner checks the MCU USB link and decides paused-job disposition; separately approve a corrective candidate, then apply [RC9_ACCEPTANCE_CHECKLIST.md](RC9_ACCEPTANCE_CHECKLIST.md) and [PHASE3P_RC9_REMEDIATION_ROADMAP.md](PHASE3P_RC9_REMEDIATION_ROADMAP.md). |
| 3Q — RC10 corrective consolidation (offline) | **Private RC10 `1.0.6.54.30-rc10` built and audited offline**: generation-aware `runtime-ready`/`boot_id` gate, early stale-marker invalidation, activation after extraction/migrations, truthful installed/effective identity and nginx status route; explicit upload+print 409 with slot/port attribution; restored four Moonraker/Klipper extruder contracts + Sprite UI fix + validation/idle/SAVE_CONFIG flow; M25 through real PauseResume with visible invalid-resume error/events; RC9 overlay shadows; multiprinter generation guard. 273 tools/24 proxy/49 catalog tests, 9 new RC10 tests, audit ok, scan 0 unresolved, overlay 7/7, runtime 3/3, real Klipper/Moonraker M25/extruder/two-slot-upload labs and packaged ARM64 nginx lab pass. 120-row matrix reviewed (9 PASS offline, 92 PARTIAL, 12 UNTESTED, 3 FAIL, 1 UNSUPPORTED, 1 DISABLED, 2 N/A). | **Offline GO for owner review and separately approved physical validation only**; RC10 not installed/flashed, no physical acceptance. Apply [RC10_ACCEPTANCE_AND_RECOVERY_GUIDE.md](RC10_ACCEPTANCE_AND_RECOVERY_GUIDE.md); hardware/job disposition, install/boot, print/M25/material, factory reset/FEL remain owner gates. |
| 3N — remaining scope decisions | Decide cloud transport/privacy (PRINT-018/NET-007), LIDA/SLR motion/AI qualification or scope exemption, V3 SE/KE/laser/small-flash profile scope; no unsupported board enablement | Recorded owner decisions; verified board profiles only; keep physical eligibility gate |
| 3N — owner-approved supervised physical acceptance | Deploy approved candidate and run §8 of the Phase 3M.1 report (security/clearance, power-loss, material-break, print/pause, calibration/thermal, camera, multi-MCU, batch, factory reset/minimal SWU/FEL recovery) with explicit per-step approval, backups, idle machine and hardware identities | No new regressions; physical power-loss recovery policy enabled only after supervised clearance/homing tests; no unattended retry; genuinely untested/unsafe items stay explicitly untested |
| RC8 packaging | **Completed offline (3N-A)**: fresh private USB SWU + config.ini, conditional minimal SWU and PhoenixSuit IMG built from `b0eae4a` + Phase 3N changes with every audited hotfix and updated overlay manifest | Offline package/audit/rehearsal gates passed; physical/install gates remain in 3N-B; never reinstall defective RC7 packages |
| RC8 acceptance | Live RC8 was repaired and activated on slot A, then owner-confirmed for real printing and reboot | **Owner-confirmed behavior** (not fully instrumented); one unexplained slot-2 restart transient remains open; original RC8 package stays defective historical |
| RC9 packaging/acceptance | Fresh private RC9 consolidation replaces the need for SSH hotfixes | **RC9 private candidate verified offline; unflashed**; RC9 physical acceptance and recovery/factory-reset tests remain separate owner gates |

## Status after Phase 3M.2 (details in report and artifacts/phase3m2/)
- **Phase 3M.2 local parity** — local lifecycle/diagnostic event bridge, bounded per-slot spool, mock transport, Moonraker history `list_objs`/count compatibility, derived per-slot `printerN_totaltime`, timelapse `saveFramesZip` fix and recursive config include-closure identity are implemented and tested offline. External cloud transport remains disabled; stock SLR/LIDA motion/AI remain blocked; no physical or RC8 action.
0. **Phase 3M power-loss prototype unsafe** — replaced by Phase 3M.1 policy-gated transactional design; automatic recovery is **disabled by default** until an owner-approved model policy and supervised physical test. Failed recovery aborts job (no file G-code, heaters off, print_stats error, bounded evidence, explicit new start needed).
1. **PRINT-011** — Phase 3M.1 transactional checkpoint/recovery implemented/tested; default-disabled pending owner policy + physical power-loss test; live deployment pending.
2. **PRINT-006/010/017** — original UI trace corrected to PAUSE/RESUME macros (M600/SWAP console text is display-only); optional M600/SWAP_RESUME conditional exactly-once compat tested; physical filament test pending.
3. **MULTI-009** — fixed offline: honest healthy=false, separate infrastructure_ok/trial eligibility; expected-offline trial commits, rollback defers; real errors/busy/unknown remain fail-safe. Live candidate trial rehearsal pending.
4. **MULTI-010** — fixed source parser for SAVE_CONFIG `#*#` z_offset; offline test passes; live recheck pending deployment.
5. **SETUP-014 / SYSTEM-019** — source/build adapter drift fixed; old live hash migratable; Klipper compat marker/status gate added for health. **Live still old until approved deployment.**
6. **P2 PRINT-018 / NET-007** — local lifecycle/diagnostic bridge, `extras.tool` compatibility API and mock transport implemented/tested; external Creality cloud/telemetry reporting **still disabled** pending owner privacy/account decision.
7. **P2 CAM-006/008 / CAM-007** — vendor camera/timelapse assets and Moonraker timelapse component verified; `saveFramesZip` fixed. Stock LIDA first-layer/flow and SLR/gphoto Klipper motion/capture hooks remain **blocked/disabled** pending complete vendor AI/laser plugins, real hardware and separate motion/AI safety qualification; CAM-005 marks the component/export path implemented offline and physical camera test pending.
8. **P2 CAL-009 / SETUP-002 / SAFETY-005/006** — V3 SE/KE unsupported, lasers disabled, small-flash fail-closed (unchanged).
9. **SYSTEM-020** — **Phase 3N-A offline candidate built/audited, PARTIAL.** RC8 private candidate exists at `1.0.6.54.28-rc8` with verified hashes and manifests; physical acceptance and final release remain pending. Never reinstall historical defective RC7 packages.

## Status after Phase 3N-A (details in report and artifacts/phase3n/)
- **Private RC8 candidate built** — rootfs `091e492950fd…`, release `e1faec8c…`, full SWU `f9b152245698…`, minimal SWU `16c420fb…`, IMG `21d952bca18c…`; private bundle `H:\Ai projects\SonicPad\artifacts\phase3c\private\rc8` with verified `SHA256SUMS`; historical RC7 bundle untouched and rechecked 14/14.
- **Overlay compatibility repaired** — RC7 packaged and Phase 3J/K live hashes for `runtime_boot.sh`/`health_supervisor.py` added to known shadows; RC7 packaged and Phase 3K live payloads accepted 18/18; real upgrade would otherwise have failed closed.
- **Rollback marker repaired** — `runtime-ready` now refreshed atomically on rollback; chroot rehearsals verified RC7/RC4 fallback trials, rejected-once marker, runtime-ready refresh and reboot stability; factory empty-UDISK seed and stale-marker replacement pass.
- **Offline validation** — 247 tools tests OK (skipped=1), 24 proxy OK, 49/49 catalog OK, 7 new Phase 3N tests, audit ok, scan 0 unresolved, 6/6 overlay + 3/3 runtime rehearsal cases, loopback-only ARM64 Klipper/Moonraker simulated print pause/resume/cancel. No physical/device/USB/cloud/recovery action.

Each remediation item must link a matrix ID, stock proof, observed candidate
defect, source root cause, minimal proposed change, dependencies, affected
hardware/data, tests including negative cases, rollback and owner gate.
Preserve [future development ideas](FUTURE_ROADMAP.md) separately; do not
expand scope before stable parity acceptance.
