# Phase 3L follow-up remediation roadmap — provisional

This is sequencing, not implementation authorization. New findings from the audit replace unverified hypotheses.

| Stage | Work | Exit gate |
|---|---|---|
| 3L | Full stock vs repaired live RC7 audit; offline reproductions; safe live read-only evidence | Exhaustive traceable matrix, prioritized defects, uncovered workflows and explicit limitations; owner review |
| 3M | Fix only approved defects, one coherent root-cause set at a time; preserve stock workflows and user data; build real regression tests | All P0/P1 closed with appropriate evidence; P2/P3 and unsupported features explicitly dispositioned; no unexplained dropped functions |
| 3N | Approved physical checks on current working device, with backups/idle and hardware-specific gates | No new regressions; owner accepts supported scope; actual unsafe/unavailable tests remain genuinely untested |
| RC8 packaging | Consolidate all validated fixes into reproducible USB SWU + config.ini and PhoenixSuit IMG, audit exact binaries and both slot effects | Full offline checks, rollback rehearsals and release manifest verified; no accidental omission of live fixes |
| RC8 acceptance | Separately approved USB installation; clean boot; stock-to-RC8 acceptance, factory reset and PC recovery as distinct gates | Verified physical behaviors and recovery or documented owner-approved release limitations; no unattended deployment |

## Initial investigation queue (not findings from a new audit)
1. Boot/runtime/overlay fixes and health semantics (including expected offline registrations vs genuine failures); rollback across versions and new/old service capabilities.
2. Missing native Creality modules/contracts: discover all endpoints, macros, status files, UI paths, firmware variants and hardware interfaces beyond already repaired discovery/BootGuide.
3. Printer coverage: verify config + board + firmware + workflow individually, evaluate V3 SE/KE based on genuine upstream or safe compatible implementation; lasers require separate safety project. Small-flash profiles remain explicit unsupported defaults unless a verified board-specific build permits the upstream reduction.
4. Printing, calibration, camera/timelapse, files, history and UI errors; prioritize functional parity rather than additional features.
5. Network/cloud/OTA and recovery: keep official automatic firmware update disabled, protect existing offline update workflows; investigate original unrelated integrations without sending real account data.
6. Final regression package including every post-RC4 live hotfix and per-version overlay migration. Preserve private recovery assets and user's settings. Never overwrite historical packages or distribute unverified images.

Each remediation item must link a matrix ID, stock proof, observed candidate defect, source root cause, minimal proposed change, dependencies, affected hardware/data, tests including negative cases, rollback and owner gate. Preserve [future development ideas](FUTURE_ROADMAP.md) separately; do not expand scope before stable parity acceptance.
