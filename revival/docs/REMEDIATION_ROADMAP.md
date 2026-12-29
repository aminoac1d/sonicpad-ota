# Phase 3L/3M/3M.1/3M.2 remediation roadmap — offline local feature parity complete

Audit milestone: 2026-12-28. Phase 3M offline implementation: 2026-12-29.
Phase 3M.1 safety/integration review: 2026-12-29 (offline only).
Phase 3M.2 local feature parity: 2026-12-29 (offline only).
Sources: [PHASE3L_AUDIT_REPORT.md](PHASE3L_AUDIT_REPORT.md),
[PHASE3M_P1_RESTORATION_AND_DRIFT_FIX_REPORT.md](PHASE3M_P1_RESTORATION_AND_DRIFT_FIX_REPORT.md)
(historical; safety-corrected), [PHASE3M1_SAFETY_INTEGRATION_REVIEW.md](PHASE3M1_SAFETY_INTEGRATION_REVIEW.md),
[PHASE3M2_LOCAL_FEATURE_PARITY_REPORT.md](PHASE3M2_LOCAL_FEATURE_PARITY_REPORT.md),
`artifacts/phase3m1/`, `artifacts/phase3m2/` and `artifacts/phase3l/`.
**Live deployment, physical tests and RC8 packaging remain unauthorized until owner review.**

| Stage | Work | Exit gate |
|---|---|---|
| 3L | Stock vs repaired live RC7 audit; offline reproductions; safe live read-only evidence | **Completed**: traceable 113-row matrix, prioritized defects, uncovered workflows, explicit limitations; owner review pending |
| 3M — offline implementation (historical; superseded by 3M.1) | Initial offline work: health/trial semantics, Klipper compat, SAVE_CONFIG touch_status parsing, Qt adapter drift fix. Its power-loss resume prototype and UI material-break claim were **unsafe/incorrect and replaced in 3M.1**; 19-test count is historical. No live deployment or RC8 packaging. | Superseded |
| 3M.1 — safety/integration review (offline) | **Completed offline**: rewrote power-loss recovery as policy-gated transactional checkpoint design (default disabled); fixed failed-resume abort, full identity/manifest consistency, real G28 + model safe_z/clearance; corrected material-break UI trace and conditional exactly-once M600/SWAP_RESUME; added compat status/health trial gate; reconciled small-flash coverage. 28 new tests; 221 tools + 24 proxy tests pass; 49 catalog loads OK. No live deployment/physical tests/RC8 packaging. | **Done offline** — owner reviews [PHASE3M1_SAFETY_INTEGRATION_REVIEW.md](PHASE3M1_SAFETY_INTEGRATION_REVIEW.md); physical gates remain |
| 3M.2 — local feature parity (offline) | **Completed offline**: local-only per-slot event/diagnostic bridge for stock 601/602/603/605/606/607/701 and local-log callbacks with bounded spool and mock-only transport; stock `extras.tool`/`compress_key701` API; Moonraker `/server/history/list_objs` alias, stock full-window count and derived per-slot `printerN_totaltime`; fixed Moonraker `saveFramesZip` `NameError`; recursive config include-closure checkpoint identity. Preserved camera/SLR/LIDA vendor assets and blocked unsafe motion/AI/cloud paths. 19 new tests; 240 tools + 24 proxy tests pass; 49 catalog loads. No live/device/network/camera/physical/RC8 action. | **Done offline** — owner reviews [PHASE3M2_LOCAL_FEATURE_PARITY_REPORT.md](PHASE3M2_LOCAL_FEATURE_PARITY_REPORT.md); SLR/LIDA/cloud and physical gates remain |
| 3N — remaining scope decisions | Decide cloud transport/privacy (PRINT-018/NET-007), LIDA/SLR motion/AI qualification or scope exemption, V3 SE/KE/laser/small-flash profile scope; no unsupported board enablement | Recorded owner decisions; verified board profiles only; keep physical eligibility gate |
| 3N — owner-approved supervised physical acceptance | Deploy approved candidate and run §8 of the Phase 3M.1 report (security/clearance, power-loss, material-break, print/pause, calibration/thermal, camera, multi-MCU, batch, factory reset/minimal SWU/FEL recovery) with explicit per-step approval, backups, idle machine and hardware identities | No new regressions; physical power-loss recovery policy enabled only after supervised clearance/homing tests; no unattended retry; genuinely untested/unsafe items stay explicitly untested |
| RC8 packaging | Build a fresh reproducible USB SWU + config.ini and PhoenixSuit IMG from current source plus approved fixes; include every post-RC4 live hotfix and updated overlay manifest | Re-run package/offline audit, exact hashes, both slot effects, rollback rehearsals; no omission of live fixes; never reinstall defective RC7 packages |
| RC8 acceptance | Separately approved USB installation, clean boot, physical acceptance and recovery as distinct gates | Verified physical behaviors and recovery or documented owner-approved limitations; no unattended deployment |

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
9. **SYSTEM-020** — **no rebuilt package / RC8 unbuilt by explicit stop boundary.** Phase 3M build integration is ready for the future packaging phase.

Each remediation item must link a matrix ID, stock proof, observed candidate
defect, source root cause, minimal proposed change, dependencies, affected
hardware/data, tests including negative cases, rollback and owner gate.
Preserve [future development ideas](FUTURE_ROADMAP.md) separately; do not
expand scope before stable parity acceptance.
