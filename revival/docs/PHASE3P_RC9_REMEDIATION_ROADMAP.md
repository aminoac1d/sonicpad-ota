# Phase 3P RC9 remediation roadmap (documentation only)

**Baseline:** `f1519e1a7787d7fd06bab65ec4903a4d7e8b2388` · **Status:** NO-GO for RC9
stable release; audit only.

This roadmap is the execution view of
[PHASE3P_RC9_FINAL_FEATURE_AUDIT_REPORT.md](PHASE3P_RC9_FINAL_FEATURE_AUDIT_REPORT.md)
and [prioritized-gaps.csv](../artifacts/phase3p/prioritized-gaps.csv). It does not
authorize fixes, installation, restart or flashing.

## Ranked sequence

| Rank | Work | Evidence / matrix | Minimal correction or acceptance | Gate / dependency |
|---|---|---|---|---|
| P0 | Make RC9 boot trial commit instead of always falling back | SYSTEM-021, SYSTEM-006; live boot-relative starts, `trial_healthy_samples=0`, rejection marker | Fix stale `runtime-ready`/service ordering so services start only after the selected release is active; add a real cold-boot A/B test requiring rc9 processes, committed trial and no rejection marker. Keep health/timeout/safety gates. | New candidate build + owner-approved cold boot |
| P0 | Stop rootfs/UI/backend labels implying RC9 when runtime is rc8 | SYSTEM-022; process exe/pointers/health vs version strings | Surface effective runtime/rejection in health/UI/status; add identity contract test. | Same candidate/reporting change |
| P1 | Fix OrcaSlicer Wi-Fi upload auto-start and slot attribution | PRINT-002/020, FILES-008/006; port-80 upstream=slot 1, configured slot 2, three 201/no-start uploads, shared gcodes root | Confirm client host/port/action; route/configure selected slot; return `print_started`/errors/effective slot; per-slot attribution; test upload-only, upload+print, busy and wrong-slot. | Owner client detail; no upload/print in audit |
| P1 | Restore Sprite extruder selection persistence | UI-012, CAL-006/007; stock UI stale value; missing stock Klipper endpoints | Restore compatible stock endpoints or map UI actions; send selected rotation distance; persist/readback per slot; test DIY/Sprite/MK8 and reboot. | No live extruder/config changes |
| P1 | Fix inserted `M25` pause + touchscreen Resume | PRINT-021/003; G-code M25, `pause_resume.is_paused=false`, real-module lab abort, M24 works | Integrate M25 with pause_resume state/position or safely map verified virtual-SD pause to M24; propagate abort errors; preserve standard PAUSE/M600/cancel/safety; test with real modules. | Supervised print separately; never force thermal/interlock bypass |
| P1 | Resolve physical MCU link and paused job | PRINT-015/022, SAFETY-003; CH341 disconnect ~18:54:03Z, job 000009 paused >11h | Owner inspects/reconnects USB MCU, then explicitly cancels/recovers or restarts under supervision; never auto-resume. Add disposition messaging and controlled recovery test. | Physical owner action; separate gate |
| P1 | Validate cold reboot/recovery only after fixing P0 | SYSTEM-011/008/013/014 | Re-verify effective RC9 after cold boot; test fallback/factory reset/clean stock-to-RC9/PhoenixSuit with verified backups. | Separate destructive approvals |
| P2 | Physical material-break, security, backup and secondary scope | PRINT-006/010/017, NET-003/005, SYSTEM-007/015/017, CAM-006/007/008, CAL-009, SAFETY-005 | Supervised material runout/swap test; LAN-only/TLS hardening review; backup/restore fixture; keep documented unavailable/disabled scope explicit. | Hardware/vendor/owner approvals |
| P3 | Documentation and acceptance hygiene | SYSTEM-020, UI-001 and historical rows | Use the new RC9 checklist/matrix; keep historical reports; update only after new evidence. | None |

## Existing packages and decision

The existing private RC9 `1.0.6.54.29-rc9` packages passed offline audit and rehearsals and
remain the baseline for review. Phase 3P did **not** build RC10 or modify firmware. The
evidence (SYSTEM-021 and three confirmed owner regressions) justifies a separately approved
corrective candidate rather than treating the current installed state as stable.

## Owner-assisted safe sequence

1. Preserve and back up; do not reset/flash during this audit.
2. Inspect/reconnect the CH341 USB MCU hardware with power/safety precautions; decide
   explicitly on cancelling the stuck print rather than resuming an >11-hour paused job.
3. Approve/build the corrective candidate; verify checksums; cold boot and require effective
   rc9 runtime, committed trial, no rejection, healthy services/MCU and identity agreement.
4. Run 15-minute read-only stability.
5. Execute the focused owner workflows in [RC9_ACCEPTANCE_CHECKLIST.md](RC9_ACCEPTANCE_CHECKLIST.md):
   OrcaSlicer upload-only/upload+print; Sprite selection/readback; M25/PAUSE/M600/cancel;
   UI/network/keyboard/language/sleep checks.
6. Separately approve factory reset, minimal SWU, clean stock-to-RC9 and PhoenixSuit/FEL
   tests only after verified backups and recovery rehearsal.

No automatic power-loss/MCU-loss resume, cloud enablement, laser enablement or unsupported
V3 SE/KE workflow is approved by this roadmap.
