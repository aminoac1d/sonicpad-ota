#!/usr/bin/env python3
"""Build the persistent Phase 3Q RC10 remediation ledger.

The ledger preserves all 120 Phase 3P matrix IDs and records the offline
remediation outcome, evidence, commit and remaining physical/dependency gate
for each row.  It is intentionally regenerable from the source matrix plus
explicit Phase 3Q annotations so a session can recover state from the repo.
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MATRIX = ROOT / "revival/artifacts/phase3p/feature-parity-matrix.csv"
OUT = ROOT / "revival/artifacts/phase3q/remediation-ledger.csv"

# IDs whose contract was actually implemented and tested in this milestone.
# Remaining PARTIAL/UNTESTED rows stay honestly partial/untested; we never
# promote them merely because static mapping or a mock exists.
FIXED = {
    "SYSTEM-006": (
        "Generation-aware runtime-ready gate, activation after extraction/"
        "migrations, boot_id in trial/ready, stale-trial rollback, health "
        "requires trial start_uptime, explicit commit/rollback identity",
        "test_phase3q_rc10.py + RC10 cold-boot/rollback chroot cases + "
        "real-procd ordering fixture",
        "fixed_tested_offline", "No physical RC10 cold boot yet"),
    "SYSTEM-021": (
        "Same generation-aware readiness and trial ordering; RC10 cold boot "
        "must commit from active release processes after trial activation",
        "RC10 runtime boot cases (A/B, stale ready, slow extraction, failed "
        "trial, rollback, reboot) and boot-gate unit/integration tests",
        "fixed_tested_offline", "Physical owner-approved RC10 cold boot required"),
    "SYSTEM-022": (
        "health.json/runtime-identity.json + read-only /sonicpad/runtime-status "
        "endpoint expose installed rootfs vs effective runtime and rejection",
        "identity unit tests, HTTP endpoint test, RC8-fallback fixture",
        "fixed_tested_offline", "UI banner/touchscreen presentation still stock"),
    "PRINT-002": (
        "Moonraker upload+print returns 409 with effective slot/start error "
        "instead of silent 201; upload-only unchanged; explicit slot port "
        "7126 documented for owner's OrcaSlicer",
        "real-Moonraker upload contract lab for all four slots + error cases",
        "fixed_tested_offline", "Owner OrcaSlicer host/port/action confirmation "
        "and real upload+print"),
    "PRINT-020": (
        "OrcaSlicer/OctoPrint upload+print failure visibility and slot identity; "
        "no automatic cross-slot redirect",
        "isolated real Moonraker upload/start lab; port-80 wrong-slot error "
        "path test; client port documentation",
        "fixed_tested_offline", "Owner-assisted upload+print with correct slot "
        "port 7126"),
    "FILES-008": (
        "Per-instance upload response now reports print_slot/effective_slot "
        "and explicit start failure; shared gcodes root retained for stock "
        "compatibility",
        "four-instance upload/attribution lab; shared-root visibility test",
        "fixed_tested_offline", "Physical multi-printer workflow test"),
    "FILES-006": (
        "Shared upload path retained; no cross-slot auto-start; wrong-slot "
        "print failure is explicit",
        "two-slot shared-root negative/positive lab",
        "fixed_tested_offline", "Owner confirms physical multi-slot behavior"),
    "UI-012": (
        "Original UI now sends selected rotation_distance; four stock "
        "extruder webhook endpoints restored with validation/idle guard and "
        "autosave persistence through SAVE_CONFIG",
        "phase3q real-Klipper endpoint lab for DIY/Sprite/MK8 getters/setters, "
        "invalid/missing/busy cases, SAVE_CONFIG readback and UI-expression test",
        "fixed_tested_offline", "Owner touchscreen save/readback + reboot"),
    "CAL-006": (
        "Stock extruder rotation/gear API contracts restored; stock_ui "
        "selection no longer sends stale rotationDistanceValue",
        "same real-Klipper extruder API lab; pressure-advance/temperature "
        "fields left separate and unchanged",
        "fixed_tested_offline", "No live extruder/calibration motion test"),
    "CAL-007": (
        "Extruder changes mark Klipper autosave pending and persist through "
        "existing SAVE_CONFIG backup/restart boundary; no partial file write",
        "SAVE_CONFIG/readback fixture and config preservation test",
        "fixed_tested_offline", "Owner-approved live save/reboot; physical "
        "extrusion calibration not performed"),
    "PRINT-003": (
        "Standard PAUSE/RESUME plus M25-inserted pause now share consistent "
        "pause_resume state; RESUME of non-paused job raises visible error",
        "real-Klipper pause_resume/VirtualSD lab (PAUSE, M25, M24, M600, "
        "cancel, repeat/invalid resume, shutdown)",
        "fixed_tested_offline", "Supervised physical print/pause/resume and "
        "material tests"),
    "PRINT-021": (
        "VirtualSD.cmd_M25 routes an active virtual-SD print through "
        "PauseResume.cmd_PAUSE (SAVE_GCODE_STATE, is_paused/sd_paused, "
        "checkpoint invalidation, local event); RESUME abort raises error",
        "phase3q real-Klipper M25 lab and unit regressions",
        "fixed_tested_offline", "Owner-assisted RC10 print with inserted M25 "
        "and touchscreen resume"),
    "PRINT-022": (
        "MCU-loss/job state remains truthful; RESUME after shutdown raises "
        "error and is not auto-run; no auto power-loss resume",
        "real-Klipper shutdown/lost-MCU lab; visible error contract; "
        "no auto-resume invariant test",
        "fixed_tested_offline", "Owner hardware USB MCU reconnect/recovery "
        "and explicit job disposition"),
}

REVIEWED_DEFAULT = {
    "PARTIAL": "reviewed_partial_no_regression_fixed_in_this_pass",
    "FAIL": "reviewed_fail_remaining_blocker",
    "UNTESTED": "reviewed_unverified_physical_or_safety_gate",
    "UNSUPPORTED": "reviewed_unsupported_scope",
    "INTENTIONALLY_DISABLED": "reviewed_disabled_by_policy",
    "N/A": "reviewed_not_applicable",
    "PASS": "reviewed_historical_pass_not_revalidated",
}


def main():
    with MATRIX.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        rid = r["id"]
        fix = FIXED.get(rid)
        if fix:
            action, evidence, status, gate = fix
        else:
            status = REVIEWED_DEFAULT.get(r["rc9_status"], "reviewed")
            action = ("Reviewed against Phase 3P/3Q evidence; no safe offline "
                      "implementation change was justified by this pass beyond "
                      "retained compatibility/regression gates.")
            evidence = r.get("reproducible_test", "")
            gate = r.get("rc9_notes", "")
        out.append({
            "row_id": rid,
            "priority": r.get("priority", "P2"),
            "issue_contract": "%s — %s" % (r.get("feature", ""), r.get("rc9_notes", "")[:240]),
            "dependencies": r.get("dependencies", ""),
            "selected_fix_or_test": action,
            "evidence": evidence,
            "status": status,
            "commit": "",
            "physical_gate": gate[:240],
            "remaining_blocker": gate[:240],
        })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[
            "row_id", "priority", "issue_contract", "dependencies",
            "selected_fix_or_test", "evidence", "status", "commit",
            "physical_gate", "remaining_blocker"])
        w.writeheader()
        w.writerows(out)
    print("ledger rows", len(out))


if __name__ == "__main__":
    main()
