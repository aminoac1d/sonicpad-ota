#!/usr/bin/env python3
"""Build the persistent Phase 3Q RC10 remediation ledger.

Reads the reviewed 120-row RC10 parity matrix and emits the durable ledger
columns required by the Phase 3Q plan.  Every matrix row is preserved; rows
without a code change are still recorded with their explicit disposition and
remaining physical/vendor/safety gate.
"""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MATRIX = ROOT / "revival/artifacts/phase3q/feature-parity-matrix.csv"
OUT = ROOT / "revival/artifacts/phase3q/remediation-ledger.csv"

ACTIONS = {
    "fixed_offline": (
        "Offline corrective implementation and regression/lab verification in "
        "this RC10 series; physical/owner gate remains."),
    "retested_offline": (
        "Reviewed and revalidated offline in RC10 without a new code change; "
        "physical/owner gate remains."),
    "unchanged_static": (
        "Reviewed; no safe offline code change identified in RC10; stock/static "
        "assessment retained pending physical/UI validation."),
    "unchanged_offline": (
        "Reviewed; prior offline test evidence retained; no new RC10 execution "
        "beyond the full suite and no live test."),
    "hardware_gate": (
        "Reviewed; cannot be closed offline because it requires physical "
        "hardware, owner supervision or safety approval."),
    "vendor_blocker": (
        "Reviewed; proprietary/vendor dependency or hardware is absent; left "
        "disabled rather than inventing compatibility."),
    "policy_disabled": (
        "Reviewed; intentionally disabled by safety policy pending dedicated "
        "owner/hardware acceptance."),
    "safety_deferred": (
        "Reviewed; safety qualification is deferred and no automatic recovery or "
        "new board eligibility was enabled."),
    "not_applicable": (
        "Reviewed; not applicable/not installed in this milestone; no RC10 live "
        "claim."),
}


def main():
    if not MATRIX.is_file():
        raise SystemExit("missing RC10 matrix; run phase3q_matrix.py first")
    with MATRIX.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 120:
        raise SystemExit("expected 120 RC10 matrix rows, got %d" % len(rows))
    out = []
    for r in rows:
        disposition = r["rc10_disposition"]
        note = r.get("rc10_notes", "")
        out.append({
            "row_id": r["id"],
            "priority": r.get("rc10_priority") or r.get("priority", "P2"),
            "issue_contract": "%s — %s" % (
                r.get("feature", ""), r.get("rc9_notes", "")[:240]),
            "dependencies": r.get("dependencies", ""),
            "selected_fix_or_test": "%s [%s]" % (
                ACTIONS.get(disposition, disposition), disposition),
            "evidence": r.get("rc10_reproducible_test", ""),
            "status": r.get("rc10_status", ""),
            "commit": r.get("rc10_commit", ""),
            "physical_gate": note[:600],
            "remaining_blocker": note[:600],
        })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[
            "row_id", "priority", "issue_contract", "dependencies",
            "selected_fix_or_test", "evidence", "status", "commit",
            "physical_gate", "remaining_blocker"], lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    print("ledger rows", len(out))


if __name__ == "__main__":
    main()
