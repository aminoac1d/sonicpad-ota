# Phase 3M — P1 workflow restoration, source/live drift resolution and touch_status fix

> **Safety review correction (Phase 3M.1, 2026-12-29):** the Phase 3M
> power-loss recovery implementation described in this historical report was
> found unsafe for deployment (fallback to new print after failure, weak
> identity/consistency, fabricated homing/geometry assumptions, incomplete
> M600→SWAP_RESUME workflow and fail-open compatibility loader). It has been
> replaced by the policy-gated transactional design in
> [PHASE3M1_SAFETY_INTEGRATION_REVIEW.md](PHASE3M1_SAFETY_INTEGRATION_REVIEW.md).
> Also, the original Fluidd-pad material-break dialog was traced to
> PAUSE/RESUME macros; its `addConsoleEntry("M600"/"SWAP_RESUME")` calls only
> write console text. Its "six small-flash profiles fail-closed" statement also
> conflated the Phase 2B x86 failures with canonical ARM64 coverage: the
> reconciled result is 36/38 full-featured builds plus HC32F460, with the four
> small AVR profiles building but not physically flash eligible (no verified
> board profile). Treat this document as historical Phase 3M context, not a
> deployment safety claim. No live deployment occurred.

**Date:** 2026-12-29 (UTC)  
**Branch:** `phase2d/native-builder-corrections`  
**Baseline:** `3764b77b7788bb070516533b647ffde2156cacb8` (Phase 3L audit)  
**Mode:** offline implementation and regression testing only. **No live
deployment, no live device writes, no RC8/SWU/IMG packaging or build.**

## 1. Outcome

Phase 3M implements the confirmed offline-actionable P1 defects from Phase 3L:

| Phase 3L finding | Phase 3M result |
|---|---|
| PRINT-011 power-loss / continue-print resume missing | Implemented in a Klipper compatibility import hook; state save/resume, preheat, position restore and safety validation tested offline |
| PRINT-006 / PRINT-017 M600 and SWAP_RESUME missing | Implemented stock-compatible M600 pause/maneuver and SWAP_RESUME behavior; unit-tested offline |
| PRINT-010 filament runout/material-break recovery | M600/SWAP_RESUME workflow restored; physical runout test remains a hardware gate |
| MULTI-009 expected offline printer triggers trial rollback | Fixed: honest `healthy=false` is separated from `infrastructure_ok`/trial eligibility; trial commits and rollback defers for expected offline; real errors/busy/unknown remain fail-safe |
| MULTI-010 touch_status false for saved z_offset | Fixed in the native config parser (`#*#` SAVE_CONFIG block now parsed); offline test added |
| SETUP-014 / SYSTEM-019 live/source Qt adapter drift | Resolved at the source/build boundary: current adapter is copied and verified during rootfs install; old live hash remains in migration known shadows. Live device intentionally not updated |
| SYSTEM-020 no rebuilt package | Remains open by explicit stop boundary: no RC8 packaging built. Build integration for Phase 3M is in place for the future packaging phase |

No live device was contacted or modified in Phase 3M. The repaired live RC7
still runs the prior Phase 3K overlay, including the old Qt adapter, until an
owner-approved deployment phase.

## 2. Files and implementation

### 2.1 Klipper compatibility layer

New files:

* `revival/tools/phase3m_klipper_compat.py` — in-memory import hook and
  compatibility patches for pinned upstream Klipper v0.14:
  * **VirtualSD power-loss state:** stock file names
    `/mnt/UDISK/<usb_serial_N>_gcode_coordinate.save` and
    `/mnt/UDISK/<usb_serial_N>_print_file_name.save`, gated by
    `/mnt/UDISK/.crealityprint/print_switch.txt`. A daemon-free background
    saver writes stock-compatible boot-safe JSON state while the print is
    active; completed/error/cancelled prints clear the state.
  * **Resume on next print:** only when the saved file basename matches the
    current job, `print_switch` is true, saved position is strictly inside
    the file, the config is not laser, saved temperature targets are within
    live heater limits, MCU serial is known, XYZE values are finite, and the
    saved config/coordinate data validates. Any failure logs and falls back
    to normal start at byte 0 (the G-code's own homing), discarding stale
    resume files.
  * **GCodeMove:** `recordPrintFileName`, `cmd_CX_SAVE_GCODE_STATE`,
    `cmd_CX_RESTORE_GCODE_STATE` and `cmd_SWAP_RESUME`. Restore follows stock
    homing/position logic adapted to RC7 fields (`allow_absolute_extrude`,
    `homing_axes="Z"`), with explicit Cartesian and delta branches. No
    `eval()` is used; file state is parsed as strict JSON / safe
    `ast.literal_eval`. Optional stock `BED_MESH_SET_DISABLE` macro call is
    omitted because no shipped Ender config defines it; omitting avoids
    aborting the restore on an undefined macro.
  * **PauseResume:** registers stock `M600` with the original
    pause/state-save/retract-lift-move-extrude sequence; stock `SWAP_RESUME`
    behavior (RESUME only when no `M600_state` exists) is registered on
    `GCodeMove`. A manual RESUME marks the next VirtualSD start as manual so
    pause/resume never falsely triggers power-loss restore.
* `revival/tools/phase3m_klipper_sitecustomize.py` — installed as
  `usr/lib/sonicpad/klipper_compat/sitecustomize.py`. It first executes the
  release's original clock guard (the next `sitecustomize.py` on PYTHONPATH),
  then installs the import hook. Failures are logged and swallowed so Klipper
  can still start upstream. No release-tree file is edited.
* `revival/tools/phase3m_compat_hotfix.py` — build-time installer/verifier:
  copies both compat files, prepends
  `PYTHONPATH=/usr/lib/sonicpad/klipper_compat:` to the four Klipper init
  scripts while preserving `$CURRENT/site/guard:...`, copies the current Qt
  adapter (see drift below), and verifies hashes/marker counts. Idempotent.

`revival/tools/phase3h_rc7_boot.py` now calls
`phase3m_compat_hotfix.install_rootfs(tree)` after the Phase 3J/3K build
steps and **before** `overlay.write_manifest`, so a future RC7/RC8 rootfs
contains the Klipper compat files and patched Klipper init scripts as its
lower/payload state. `test_phase3i_rc7_architecture` fixture was updated to
carry realistic Klipper init `PYTHONPATH` anchors.

### 2.2 Health/trial semantics — MULTI-009

`revival/tools/phase3_assets/usr/lib/sonicpad/health_supervisor.py`:

* `is_expected_offline_slot()` classifies a configured, service-enabled
  printer as expected offline only when **all** hold: Moonraker reachable,
  `klippy_connected=true`, Klipper state `error`, error message contains
  `unable to connect`/`failed to connect`, print_stats known idle
  (`standby`/`complete`/`cancelled`), and the stock slot serial link
  `/dev/serial/by-id/usb_serial_<N>` is absent.
* `classify_klipper()` returns all Klipper errors, expected-offline slots and
  unexpected-error slots. `check_services()` exposes:
  * `healthy`: remains **false** when a configured printer is offline (honest
    user-facing health; preserves Phase 3J regression);
  * `infrastructure_ok`: true when release verify/freshness are good, no
    unexpected Klipper error, and no busy/unknown slot. Expected offline alone
    does not clear it;
  * `expected_offline_slots` and `unexpected_klipper_errors`.
* `trial_eligible(details, trial)` counts only eligible samples; expected
  offline does not block commit, busy/unknown/rollback-requested/unexpected
  errors do. The main loop commits after `trial_samples` and only enters the
  timeout-rollback branch when not eligible.
* `attempt_rollback(..., allow_expected_offline=True)` returns
  `deferred_expected_offline` for expected-offline-only safety snapshots. A
  failed release verification calls it with `allow_expected_offline=False`, so
  a genuinely broken release still rolls back even when a printer is offline;
  busy/unknown deferral is unchanged.

Offline verification:
* expected-offline → `healthy=false`, `expected_offline_slots=[2]`,
  `unexpected_klipper_errors=[]`, `infrastructure_ok=true`, `trial_eligible=true`;
* real missing-include error with serial absent → unexpected error,
  `infrastructure_ok=false`, no trial eligibility;
* MCU unable-to-connect while serial link exists → unexpected error;
* busy/unknown/rollback_requested → blocked;
* simulated trial with 3 samples commits with 0 rollbacks while `healthy`
  remains false; simulated rollback probe now returns
  `deferred_expected_offline` and calls `rollback_trial` 0 times (Phase 3L
  probe previously recorded `rolled_back` / 1 call).

### 2.3 touch_status — MULTI-010

`revival/tools/phase3k_multiprinter.py::read_config_info()` previously skipped
all comment lines, including Klipper's SAVE_CONFIG effective-config lines
`#*# [bltouch]` / `#*# z_offset = 2.100`. It now strips only the `#*#` prefix
and treats the saved block as active config. Active `[bltouch] z_offset` and
plain comments behave as before. Result: saved `z_offset = 2.100` yields
`bltouch_z_offset=2.100`, so the native Moonraker compat builds
`touch_status=true` consistently with the vendor endpoint.

### 2.4 Source/live drift — SETUP-014 / SYSTEM-019

Phase 3L found the live Qt adapter was `1538e6a1…` while current source is
`01f2075b…` (F103 64 KiB fix). Phase 3M:

* `phase3m_compat_hotfix.install_rootfs()` overwrites any stale adapter in a
  rootfs build tree with current `phase3f_qt_bridge_compat.py`, verifies the
  hash, and runs before `overlay.write_manifest`. A new candidate therefore
  carries the current adapter in its desired overlay manifest.
* `phase3h_overlay_migration.KNOWN_SHADOWS` already lists the old live
  `1538e6a1…` hash for this path, so an overlay migration from the current
  live upper to the new desired adapter is permitted and verified.
* Tests assert current source hash equals the Phase 3F/RC6 pin and installer
  hash, old live hash is migratable, and an intentionally stale tree adapter is
  replaced by current source.

**Important boundary:** the live device was not changed. The live RC7 still
serves the old adapter until an owner-approved deployment. `SYSTEM-019`
remains a live gap pending that deployment.

## 3. Offline verification

* Full suite: **212 tools tests OK (skipped=1)** and **24 routing-proxy tests
  OK** (previous baseline 193 + 19 new Phase 3M tests).
* Real pinned Klipper catalog loader: **49/49 ready/migrated catalog configs
  OK** (26.2 s).
* New Phase 3M tests (`test_phase3m_parity.py`, 19 tests):
  * touch_status saved `#*#` parse and active/comment behavior;
  * expected-offline vs real error vs serial-present failure;
  * busy/unknown/rollback eligibility and trial commit without rollback;
  * rollback deferral for expected offline, while failed verification rolls
    back with `allow_expected_offline=False`;
  * adapter drift pin/migratability and rootfs install replacement;
  * GCodeMove record/save/restore power-loss state, fail-closed corrupt state,
    SWAP_RESUME stock behavior;
  * PauseResume M600 registration and sequence, manual RESUME flag;
  * VirtualSD valid resume (preheat, G28, XYZE, M221), mismatch/disabled/range
    fail-closed, manual resume skip, saver stock file format, cancel clearing,
    normal work_handler completion;
  * subprocess sitecustomize import hook against real pinned RC7
    `extras.gcode_move`, `extras.pause_resume`, `extras.virtual_sdcard`.
* Evidence: `artifacts/phase3m/offline-validation.json`,
  `phase3m-unit-tests.log`, `full-suite-tools.log`, `routing-proxy.log`,
  `real-klipper-catalog.log`, `audit-defect-recheck.json`,
  `source-hashes.json`, `remediation-status.json`.

All tests are offline temporary-fixture tests; none ran Klipper hardware,
motion, heating, G-code execution on a printer, MCU, camera, cloud or device.

## 4. Remaining gaps and owner gates

| Item | Status after Phase 3M | Remaining gate |
|---|---|---|
| Physical power-loss / continue-print | Offline implementation and state-machine tests only | Owner-approved test on idle backed-up device; actual power interruption not simulated |
| Physical M600 / SWAP_RESUME and filament runout | Offline command/state tests only | Owner-approved supervised filament/extrude/runout test |
| Live deployment of Phase 3M | **Not performed (explicit boundary)** | Owner review + approved deployment; live still old adapter/Klipper code |
| Physical print, pause/resume, homing, heating, PID, calibration | Untested in 3L/3M | Separate owner-approved hardware tests; thermal/motion safety gates |
| Actual batch print and four physical MCUs | Untested; fail-closed guard only | Appropriate hardware and owner approval |
| LIDA first-layer/flow, SLR/gphoto timelapse and stock cloud/lifecycle events | P2, not implemented in Phase 3M | Owner decision restore vs scope exemption; cloud/privacy/hardware tests; no real cloud contact |
| V3 SE/V3 KE `prtouch_v2`/`z_compensate`; lasers; six small-flash profiles | V3 SE/KE unsupported; lasers disabled; small-flash fail-closed | Owner scope decision; no unsafe enablement |
| `SYSTEM-020` rebuilt package / RC8 | **Not built — intentionally stopped** | Owner reviews Phase 3M; separate packaging phase; never reinstall historical defective RC7 |
| Delta power-loss path | Ported branch present, no physical delta test | Hardware/owner acceptance before claim |

## 5. Stop

Phase 3M implementation is complete for the offline code scope above. RC8
packaging, live deployment and physical tests were not performed and remain
blocked on owner review and separate approval.
