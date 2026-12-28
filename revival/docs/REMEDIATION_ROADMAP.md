# Phase 3L follow-up remediation roadmap — proposed, NOT AUTHORIZED

Audit milestone: 2026-12-28. Source: [PHASE3L_AUDIT_REPORT.md](PHASE3L_AUDIT_REPORT.md),
113-row matrix (`artifacts/phase3l/feature-parity-matrix.csv`) and
`artifacts/phase3l/evidence-index.json`. **No implementation is authorized by
this document. Owner review is the first gate.**

| Stage | Work | Exit gate |
|---|---|---|
| 3L | Stock vs repaired live RC7 audit; offline reproductions; safe live read-only evidence | **Completed**: traceable 113-row matrix, prioritized defects, uncovered workflows, explicit limitations; owner review pending |
| 3M — owner decision | Decide each P1/P2 disposition: restore stock feature vs explicit scope exception. Start only after review | Recorded owner decisions for F-01..F-06 and unsupported V3 SE/KE, lasers, small-flash scope |
| 3M — approved remediation (order proposed) | 1) Health/trial offline semantics (MULTI-009) without weakening real failures/busy/unknown safety; 2) restore stock power-loss resume (PRINT-011); 3) restore M600/SWAP_RESUME material-break workflow (PRINT-006/010/017); 4) live/source Qt adapter parity (SETUP-014/SYSTEM-019); 5) then approved P2/P3 items (PRINT-018 cloud/lifecycle events, CAM-006/007/008 LIDA/SLR hooks, touch_status, history/total)** | Each change has stock proof, minimal diff, offline positive/negative tests, rollback, no data loss, no guard weakening; preserve all prior fixes |
| 3N — approved physical checks | Owner-supervised printer tests per operation (power-loss, material-break, print/pause, calibration/thermal, camera, multi-MCU, actual batch, factory reset/minimal SWU/FEL recovery), with backups/idle/hardware identities | No new regressions; supported scope accepted; genuinely untested/unsafe items stay explicitly untested |
| RC8 packaging | Build a fresh reproducible USB SWU + config.ini and PhoenixSuit IMG from current source plus approved fixes; include every post-RC4 live hotfix and updated overlay manifest | Re-run package/offline audit, exact hashes, both slot effects, rollback rehearsals; no omission of live fixes; never reinstall defective RC7 packages |
| RC8 acceptance | Separately approved USB installation, clean boot, physical acceptance and recovery as distinct gates | Verified physical behaviors and recovery or documented owner-approved limitations; no unattended deployment |

## Findings queue (confirmed; see report for evidence and minimal approaches)
1. **P1 PRINT-011** — stock Creality power-loss/continue-print state machine and
   `CX_SAVE/RESTORE_GCODE_STATE` absent in RC7 upstream; `print_switch` true live.
2. **P1 PRINT-006/010/017** — stock `M600`/`SWAP_RESUME` material-break/filament
   swap commands absent; original UI sends them.
3. **P1 MULTI-009** — expected offline registered printer makes trial rollback
   proceed after timeout; preserve real-failure visibility and busy/unknown gates.
4. **P2 PRINT-018 / NET-007** — stock Klipper lifecycle/cloud callbacks and
   `extras/tool.py reportInformation` missing; decide restore vs cloud scope.
5. **P2 CAM-006/008 / CAM-007** — LIDA first-layer/flow hooks and SLR/gphoto/
   Klipper timelapse hooks missing; standard Moonraker timelapse remains.
6. **P2 SETUP-014 / SYSTEM-019** — live Qt adapter stale vs source for F103
   64 KiB; rebuild/deploy from single manifest.
7. **P2 CAL-009 / SETUP-002 / SAFETY-005/006** — V3 SE/KE unsupported, lasers
   intentionally disabled, small-flash profiles fail-closed; owner scope.
8. **P3 MULTI-010** — touch_status parsing of saved z_offset; minor alignment.

Each remediation item must link a matrix ID, stock proof, observed candidate
defect, source root cause, minimal proposed change, dependencies, affected
hardware/data, tests including negative cases, rollback and owner gate.
Preserve [future development ideas](FUTURE_ROADMAP.md) separately; do not
expand scope before stable parity acceptance.
