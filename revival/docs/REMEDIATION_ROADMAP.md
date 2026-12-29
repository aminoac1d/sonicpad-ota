# Phase 3L/3M remediation roadmap — Phase 3M offline implementation complete

Audit milestone: 2026-12-28. Phase 3M offline implementation: 2026-12-29.
Sources: [PHASE3L_AUDIT_REPORT.md](PHASE3L_AUDIT_REPORT.md),
[PHASE3M_P1_RESTORATION_AND_DRIFT_FIX_REPORT.md](PHASE3M_P1_RESTORATION_AND_DRIFT_FIX_REPORT.md),
`artifacts/phase3m/remediation-status.json`. **Live deployment, physical tests
and RC8 packaging remain unauthorized until owner review.**

| Stage | Work | Exit gate |
|---|---|---|
| 3L | Stock vs repaired live RC7 audit; offline reproductions; safe live read-only evidence | **Completed**: traceable 113-row matrix, prioritized defects, uncovered workflows, explicit limitations; owner review pending |
| 3M — offline implementation (this phase) | Implemented: health/trial expected-offline semantics (MULTI-009), Klipper compat for power-loss resume (PRINT-011), M600/SWAP_RESUME material-break (PRINT-006/010/017), SAVE_CONFIG touch_status parsing (MULTI-010), source/build Qt adapter drift fix (SETUP-014/SYSTEM-019). 19 new tests; 212+24 regression tests and 49 real-Klipper catalog loads pass. No live deployment or RC8 packaging. | **Done for offline code scope** — physical gates and live deployment remain |
| 3M — owner decision / remaining scope | Review Phase 3M report; decide physical test window and remaining P2 items (PRINT-018 cloud/lifecycle events, CAM-006/007/008 LIDA/SLR hooks), V3 SE/KE/laser/small-flash scope, and when to deploy the next candidate | Recorded owner decisions; separate authorized physical-test/deployment phase |
| 3N — approved physical checks | Owner-supervised printer tests per operation (power-loss, material-break, print/pause, calibration/thermal, camera, multi-MCU, actual batch, factory reset/minimal SWU/FEL recovery), with backups/idle/hardware identities | No new regressions; supported scope accepted; genuinely untested/unsafe items stay explicitly untested |
| RC8 packaging | Build a fresh reproducible USB SWU + config.ini and PhoenixSuit IMG from current source plus approved fixes; include every post-RC4 live hotfix and updated overlay manifest | Re-run package/offline audit, exact hashes, both slot effects, rollback rehearsals; no omission of live fixes; never reinstall defective RC7 packages |
| RC8 acceptance | Separately approved USB installation, clean boot, physical acceptance and recovery as distinct gates | Verified physical behaviors and recovery or documented owner-approved limitations; no unattended deployment |

## Status after Phase 3M (details in report and remediation-status.json)
1. **PRINT-011** — offline Klipper compatibility implemented and tested; physical power-loss test and live deployment pending.
2. **PRINT-006/010/017** — M600/SWAP_RESUME offline implemented and tested; physical filament/material-break test pending.
3. **MULTI-009** — fixed offline: honest healthy=false, separate infrastructure_ok/trial eligibility; expected-offline trial commits, rollback defers; real errors/busy/unknown remain fail-safe. Live candidate trial rehearsal pending.
4. **MULTI-010** — fixed source parser for SAVE_CONFIG `#*#` z_offset; offline test passes; live recheck pending deployment.
5. **SETUP-014 / SYSTEM-019** — source/build adapter drift fixed; old live hash migratable. **Live still old until approved deployment.**
6. **P2 PRINT-018 / NET-007** — stock lifecycle/cloud callbacks and `extras/tool.py reportInformation` **still missing; remaining compatibility gap** (owner decision).
7. **P2 CAM-006/008 / CAM-007** — LIDA first-layer/flow and SLR/gphoto/Klipper timelapse hooks **still missing; remaining compatibility gap** (owner decision).
8. **P2 CAL-009 / SETUP-002 / SAFETY-005/006** — V3 SE/KE unsupported, lasers disabled, small-flash fail-closed (unchanged).
9. **SYSTEM-020** — **no rebuilt package / RC8 unbuilt by explicit stop boundary.** Phase 3M build integration is ready for the future packaging phase.

Each remediation item must link a matrix ID, stock proof, observed candidate
defect, source root cause, minimal proposed change, dependencies, affected
hardware/data, tests including negative cases, rollback and owner gate.
Preserve [future development ideas](FUTURE_ROADMAP.md) separately; do not
expand scope before stable parity acceptance.
