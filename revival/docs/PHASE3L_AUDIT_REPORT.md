# Phase 3L — Comprehensive original Creality feature parity audit

**Date:** 2026-12-28 (UTC; live snapshot 2026-12-27T21:00Z)  
**Branch:** `phase2d/native-builder-corrections`  
**Audit baseline:** `190b64fadc29ca33bb94b9e2dceaeddae45a2390` (verified descendant of
engineering baseline `448ff928e1fe39c9004a9fdeb60172fd4740715e`; local and
remote branch were reconciled before the audit).  
**Verdict:** **AUDIT COMPLETE — OWNER REVIEW REQUIRED. NOT APPROVED FOR RC8.**
No fixes were implemented and no RC8 image/SWU was built. The repaired live
device was inspected read-only only; there were **no device writes, service
starts/stops, reboot, USB bind/unbind, file operations, G-code, motion/heating,
MCU access/flash, cloud contact or OTA activation** in Phase 3L.

> **Post-audit Phase 3M update (2026-12-29):** offline implementation of the
> P1 code findings is recorded in
> [PHASE3M_P1_RESTORATION_AND_DRIFT_FIX_REPORT.md](PHASE3M_P1_RESTORATION_AND_DRIFT_FIX_REPORT.md)
> and `artifacts/phase3m/remediation-status.json`. Power-loss resume,
> M600/SWAP_RESUME, health/trial expected-offline semantics and saved
> touch_status were implemented offline; source/build Qt adapter drift was
> fixed. Live deployment, physical tests and RC8 packaging were not performed.
> The 113-row matrix below remains the Phase 3L audit baseline.

## 1. Executive summary

The repaired live RC7 is substantially stock-preserving: original Linux/kernel,
QML/Qt shell, Fluidd/Mainsail/web assets, vendor Django/Cython backend, stock
recovery resources and nearly all config/preset assets remain. The Phase 3I/J/K
fixes are present in the live merged state (native `/machine/multi_machine`,
`/machine/get_machine_info`, live `printerN_stat`, 4-slot mapping, BootGuide
helper migration, OTA isolation, transactional overlay).

However, **replacing Creality-patched Klipper/Moonraker with upstream versions
removed a set of original Creality Klipper extensions that are not visible in
the earlier high-level acceptance checks**. The most important confirmed
regressions are outside the multi-printer bootstrap:

1. **P1 — Power-loss resume is not implemented on RC7.** Stock Creality
   `virtual_sdcard.py` + `gcode_move.py` implement `print_switch`-controlled
   `*_gcode_coordinate.save` / `*_print_file_name.save`, `CX_SAVE_GCODE_STATE`,
   `CX_RESTORE_GCODE_STATE` and resume-on-start. None of those symbols or state
   handling exist in RC7 Klipper v0.14. The live `print_switch.txt` is
   `{"switch": true}`, so the stock feature is enabled on this device but has
   no implementation. **PRINT-011**.
2. **P1 — The original filament-swap / material-break UI workflow is broken.**
   The stock Fluidd-pad dialog sends `M600` and then `SWAP_RESUME`; stock
   `pause_resume.py` registers `M600` (L22/L200) and stock `gcode_move.py`
   implements `SWAP_RESUME` (L228). RC7 upstream registers only
   `PAUSE/RESUME/CLEAR_PAUSE/CANCEL_PRINT` and has no `SWAP_RESUME`.
   **PRINT-006 / PRINT-010 / PRINT-017**.
3. **P1 — Health semantics would roll back a release trial when a registered
   printer is merely disconnected.** A disposable offline probe of current
   `health_supervisor.py` shows: an offline registered printer makes
   `healthy=false` (expected), but it is classified `state=idle` with
   `busy_slots=[]`, `unknown_slots=[]`; `attempt_rollback()` therefore completes
   `rolled_back` on the trial-timeout branch instead of deferring or distinguishing
   an expected offline printer from an infrastructure failure. No live trial was
   run and no fix was made. **MULTI-009**.
4. **P2 — Several additional stock Creality Klipper features have no RC7
   implementation:** LIDA first-layer/flow detection hooks, SLR/gphoto timelapse
   hooks, print-history/cloud reporting callbacks (`extras/tool.py`,
   `record_local_log`, `record_log_to_remote_sererver`, `reportInformation` key
   events). **CAM-006/007/008, PRINT-018, PRINT-009, PRINT-013, NET-007**.
5. **P2 — Live/source drift:** the live RC7 Qt adapter (`phase3f_qt_bridge_compat.py`)
   is the older `1538e6a1…` build and rejects an STM32F103 64 KiB bootloader
   request, while current repo source is `01f2075b…`, accepts it and emits
   `CONFIG_STM32_FLASH_START_10000=y`; the live manifest still pins the old
   adapter. **SETUP-014 / SYSTEM-019**.
6. **P3 — minor parity mismatch:** native `/machine/multi_machine` reports
   `touch_status=false` for the live Ender-3 S1 Plus while vendor
   `get_multi_printer_info` reports `true`; saved `z_offset` is in SAVE_CONFIG
   `#*#` lines the compat parser ignores. **MULTI-010**.

### Matrix totals (after audit)

| Candidate status | Rows |
|---|---:|
| PASS | 10 |
| PARTIAL | 72 |
| FAIL | 13 |
| UNTESTED | 15 |
| UNSUPPORTED | 1 |
| INTENTIONALLY_DISABLED | 1 |
| N/A (stock not present / project-specific) | 1 |
| **Total** | **113** |

Stock status: 108 CONFIRMED, 3 NOT_PRESENT, 2 UNVERIFIED. Severity:
3 P0, 17 P1, 22 P2, 3 P3, 58 UNTRIAGED, 10 NONE. Evidence level for candidate:
21 LIVE_API, 43 OFFLINE, 48 STATIC, 1 NONE. `PASS` is only 10 rows; most rows
are `PARTIAL`/`UNTESTED` because physical printing, heating, calibration,
cameras, network/cloud and hardware recovery were outside the read-only audit
boundary, not because they are known broken.

### Per-domain totals

| Domain | Rows | PASS | PARTIAL | FAIL | UNTESTED | Other | Confirmed P1/P2/P3 |
|---|---:|---:|---:|---:|---:|---|---:|
| UI | 11 | 0 | 11 | 0 | 0 | — | 0 |
| SETUP | 14 | 1 | 11 | 1 | 1 | — | 5 P2 |
| MULTI | 10 | 4 | 3 | 2 | 1 | — | 2 P1, 1 P3 |
| PRINT | 18 | 0 | 7 | 5 | 6 | — | 9 P1, 5 P2, 1 P3 |
| CAL | 9 | 0 | 7 | 0 | 1 | 1 UNSUPPORTED | 1 P1, 1 P2 |
| FILES | 7 | 1 | 6 | 0 | 0 | — | 0 |
| CAM | 8 | 0 | 3 | 3 | 2 | — | 6 P2 |
| NET | 8 | 0 | 8 | 0 | 0 | — | 2 P2 |
| SYSTEM | 20 | 1 | 14 | 2 | 2 | 1 N/A | 4 P1, 1 P2, 1 P3 |
| SAFETY | 8 | 3 | 2 | 0 | 2 | 1 INTENTIONALLY_DISABLED | 2 P2 |

`P1/P2/P3` in the last column includes open verification-gate rows (P0/P1
untested items) and scope exceptions; see matrix for exact rows. `N/A`:
SYSTEM-012 (project-specific optional minimal-write SWU; stock status
NOT_PRESENT). SYSTEM-019/020 also have stock status NOT_PRESENT because they are
project reproducibility/release invariants, but candidate statuses FAIL P2/P1.

## 2. References, acquisition and freeze

* **Stock reference:** preserved official Creality Sonic Pad
  `V1.0.6.54.20` RAR, SHA-256
  `c3fe60aba85ce73b6cfcd98380608097932cafa54b8819fa40366fe21ab41293`,
  407,166,234 bytes; extracted rootfs. Provenance is recorded in
  `STOCK_RECOVERY_GUIDE.md` and `artifacts/phase1/backup-sha256.txt`.
  No second stock pad was available; the only repaired device was **not**
  flashed or reset to inspect stock.
* **Candidate:** live repaired RC7 read-only snapshot
  `2026-12-27T21:00:07Z`: `/etc/sonicpad-release` base `1.0.6.54.20`, rootfs
  `1.0.6.54.27-rc7`, runtime `rc7`; `current -> releases/rc7`,
  `previous -> releases/rc4`; kernel `4.9.191 aarch64`; overlay ledger applied,
  manifest SHA-256 `9d165457…f40798`; health sample 4690, `healthy=true`.
* **Current live fixture differs from the earlier Phase 3K snapshot:** the owner
  has since moved/registered the setup so the only registered printer is
  **slot 2** (`default_printer=2`), with only `usb_serial_2` present and port
  7126 ready. Slots 1/3/4 are unregistered/disconnected. The Phase 3K
  two-printer/USB1 screenshot and batch tests are therefore **historical**,
  not a claim about the current fixture.
* **Reference tree fingerprints** (`evidence/stock-reference-freeze.json`):
  stock vs RC7 lower compare 2,586 vs 2,481 files in the scoped subtrees:
  45 added, 150 removed, 37 changed. Full identities in the evidence file.
  Stock `fluidd`, `mainsail`, `web` and `script` trees are **byte-identical**
  in RC7 lower; `fluidd-pad` differs only in the one Phase 3F patched chunk;
  `CrealityPrint` differs only in three `cxthingsboard*.so` one-byte port
  patches (`8003`/`8004` → `8005`, no cloud module removed). 65/65 stock
  printer preset config files remain (four presets are Phase 3J migrated;
  one helper changed to the shared upload path); 32 stock prebuilt firmware
  files became 18 active files plus legacy quarantine (BootGuide manifest
  covers generated assets; V3 SE remains unsupported).
* **Evidence limitations:** no second stock hardware; no fresh stock flash;
  no physical multi-MCU (only one MCU attached), no actual batch print, no
  current power-loss, thermal, motion, calibration, camera, cloud, factory
  reset or recovery test. No current browser automation; the verified
  browser menu is historical Phase 3K evidence on an earlier fixture. Tree
  fingerprints exclude large legacy env/toolchain trees and raw firmware
  internals.

## 3. Method and reproducibility

1. Reconciled branch/remote and froze commit `190b64f` (verified ancestor of
   `448ff92`; remote branch matches).
2. Extracted actual stock UI/API/native surfaces:
   130 Vue route declarations, 142 API method literals, 119
   endpoint/event literals, 14 locale bundles, 7 QML bridge methods,
   123 vendor Cython module names, 42 stock init scripts. Static-only;
   literal extraction is not a runtime trace and includes hidden/dev/laser/cloud
   pages. Full inventory in `evidence/stock-ui-api-native-extraction.json`.
3. Compared stock vs pinned RC7 Klipper v0.14.0 source by AST symbol names
   and file presence (`evidence/stock-vs-rc7-klipper-symbol-diff.json`), then
   manually checked source references for stock-only extensions
   (`evidence/stock-source-references.md`).
4. Compared stock vs RC7 lower rootfs file SHA-256 deltas in user-facing
   subtrees and verified stock vs current source hashes for hotfix assets.
5. Ran fresh offline baseline: **193 tools tests OK (skipped=1)**,
   **24 routing-proxy tests OK**, real pinned Klipper loader over all **49**
   ready/migrated catalog configs **OK**. Logs in `evidence/baseline-*.log`.
6. Collected safe live read-only snapshot: only read-only files/process
   inspection and allowlisted GETs; no service control, writes, reboots, USB
   or G-code. Sanitized (no serial/MAC/SSID/user G-code names).
7. Ran audit-only disposable probes for current health/trial code and for
   live-vs-source Qt adapter (`phase3l_audit_checks.py`, evidence JSONs).
   No implementation was changed by these probes.
8. Built the expanded inventory/matrix and the discovered-vs-covered
   crosswalk; every row links stock evidence and candidate evidence in
   `evidence-index.json`.

### Crosswalk coverage (mapping coverage, not behavioral coverage)

| Inventory | Total | Mapped to matrix rows | Unclassified |
|---|---:|---:|---:|
| Stock Vue routes | 130 | 130 | 0 |
| API method literals | 142 | 142 | 0 |
| Endpoint/event literals | 119 | 119 | 0 |
| Vendor Cython modules | 123 | 123 | 0 |
| QML bridge methods | 7 | 7 | 0 |
| Stock init scripts | 42 | 42 | 0 |
| Stock-only Klipper symbols | 230 | 230 | 0 |
| Stock-only Klipper files | 4 | 4 | 0 |

**Important:** these are heuristic keyword mappings. 100% mapping means every
discovered item points at at least one matrix row, not that every workflow
passed or every backend method exists. `ui-api-native-crosswalk.json` keeps
all rows, classification (including frontend-internal method/event names
that are not HTTP endpoints) and the mapping limitations. No unclassified
items remain in these particular inventories; menus/dialogs without distinct
route literals and dynamic URLs remain a documented coverage limit.

## 4. Confirmed findings, root cause and minimal approach

### F-01 (P1) Power-loss / continue-print contract missing — PRINT-011

**Stock proof:** `virtual_sdcard.py` reads `print_switch.txt` (L820-856),
saves `*_gcode_coordinate.save` and `*_print_file_name.save` during printing
(L1021-1232), restores on startup (L856-909), and `gcode_move.py` implements
`cmd_CX_SAVE_GCODE_STATE` L270 / `cmd_CX_RESTORE_GCODE_STATE` L284 /
`recordPrintFileName` L232. The stock UI calls
`/settings/multimachine/?method=get_continue_print` and continues via
`printerPrintStart` / `confirmContinuePrint`.

**Candidate:** RC7 Klipper v0.14 has none of these symbols/state files;
`print_switch.txt` is `{"switch": true}` live, and `print_activate_continue_print`
is currently `false` with no interrupted print state (normal idle). No
power-loss behavior was tested live. **Minimal approach:** port the stock
power-loss state machine and commands as a compatibility extension on pinned
v0.14 (or a reviewed equivalent that saves safe position/file/state and resumes
only with stock guards), leaving standard resume/pause untouched. **Owner
decision needed:** restore vs scope-exempt (not recommended for data-loss
risk). **Acceptance:** offline state-file/negative-resume tests + owner-approved
physical power-cut test on a test print; never induce on live heater/motion
session in 3L.

### F-02 (P1) Filament swap / material-break commands missing — PRINT-006/010/017

**Stock proof:** stock `pause_resume.py` registers `M600` L22 and implements
`cmd_M600` L200-220; stock `gcode_move.py` implements `cmd_SWAP_RESUME` L228.
The original UI (`fluidd-pad/js/chunk-31668f64.54476b1e.js`) sends `M600`
when pausing for material change and `SWAP_RESUME` when resuming. RC7 upstream
`pause_resume` registers only PAUSE/RESUME/CLEAR_PAUSE/CANCEL_PRINT; no
`SWAP_RESUME` exists. Normal extruder UI commands remain (static only).
**Minimal approach:** restore stock-compatible M600/SWAP_RESUME commands
(prefer exact upstream-compatible port of stock behavior with tests) or a
reviewed safe macro mapping; do not weaken pause/resume safety. **Acceptance:**
offline command registration/state tests, then owner-approved physical
filament/material-break test.

### F-03 (P1) Expected offline registered printer triggers trial rollback — MULTI-009

**Observed:** `phase3l_audit_checks.py` monkeypatches current
`health_supervisor.py` in a temp root. With one configured printer classified
`state=idle` + `klipper_error=true`:
* `check_services()` → `healthy=false`, `errors=["slot 2: Klipper not ready:
  mcu 'mcu': Unable to connect"]`, `busy_slots=[]`, `unknown_slots=[]`.
* `attempt_rollback(root, trial, restart_script=...)` → `outcome=rolled_back`,
  `rollback_trial_called=1`.

This is a **new-project health/trial semantics defect**, not an upstream
Creality feature. It does not hide the real slot failure (health is honestly
false), but it confuses a configured printer that is expected to be offline
with an infrastructure failure and would roll back a healthy release after the
trial timeout. It must not be fixed by forcing `healthy=true` or by ignoring
all printer errors. **Minimal approach:** define separate states
`configured-offline/expected` vs `klipper-error/unknown` and a documented
trial-commit policy; preserve `busy`/`unknown` deferral and real failure
rollback. **Acceptance tests:** offline registered only, real error, unknown,
busy, mixed slots, trial timeout/commit/rollback, no rollback while printing.
**Owner decision required.**

### F-04 (P2) Stock Klipper cloud/lifecycle event bridge missing — PRINT-018, NET-007, CAM-006/007/008

Stock `klippy.py::_record_local_log` (L302-348), `virtual_sdcard.py`
`_record_local_log` L1446 / `_record_local_log_start_print` L1464,
`extras/tool.py` `reportInformation`/`compress_key701` and event calls in
`gcode.py`, `pause_resume.py`, `probe.py`, `bed_mesh.py`,
`filament_switch_sensor.py` form a Creality cloud/diagnostic event contract.
Stock `virtual_sdcard.py` also contains LIDA first-layer/flow hooks
(`lida_detect` L423, `flow_detect` L719, first-layer completion L81/L102) and
SLR/gphoto timelapse hooks (`check_slr_camera` L612, `_capture_slr_gphoto*`
L687-715, `create_video` L476, `timelapse_move` L1381). RC7 upstream has none
of `extras/tool.py` or these hooks. The **local** camera/timelapse standard
Moonraker component and most AI backend modules remain; cloud/account behavior
was not contacted and is unproven. **Minimal approach (only if owner wants
these features):** add narrowly scoped compatibility hooks/events after
privacy/safety review, test with recorded/mock data; do not send real telemetry
or create cloud accounts in audit. **Alternative:** explicit owner scope
exemption for cloud reporting/LIDA/SLR, recorded in matrix. **Acceptance:**
mock event tests, camera/AI hardware tests, separate cloud/privacy approval.

### F-05 (P2) Live Qt adapter drift — SETUP-014, SYSTEM-019

Current live `usr/lib/sonicpad/phase3f_qt_bridge_compat.py` SHA-256
`1538e6a1a90d4279de93c2b4b818304bb7d05b2cfc5ab22ff961bcc36b34c69d` rejects a
stock F103 64 KiB request
(`QtBridgeCompatError: bootloader offset exceeds profile flash size`). Current
repo `phase3f_qt_bridge_compat.py` SHA-256
`01f2075b43eb99d6d37abd689e8ad55e92de87010cde5805ba93b16e35ffba70` accepts the
identical request and emits `CONFIG_STM32_FLASH_START_10000=y`. The live
`overlay-managed/current/manifest.json` still pins the old adapter; other
inspected hotfix hashes match (`phase3j_bootguide_compat.py`, `phase3k`,
health, virtual_sd, manage wrapper). This is a deployment/reproducibility
gap, not a source regression. **Minimal approach:** build next candidate from
a single pinned source manifest and verify every managed hash after activation;
test F103 64 KiB generate/export physically after owner approval. **No fix or
deployment done in 3L.**

### F-06 (P2/P3) Scope exceptions and minor gaps

* **CAL-009 / SETUP-002:** Ender-3 V3 SE (catalog `bg-20`) and V3 KE
  (non-catalog) depend on stock-only `prtouch_v2.py` and `z_compensate.py`;
  unsupported. Other 49 ready/migrated catalog configs load. Lasers
  (`SAFETY-005`) are **INTENTIONALLY_DISABLED**; small-flash/AVR profiles
  remain fail-closed pending board qualification. **Phase 3M.1 correction:**
  canonical ARM64 coverage is 36/38, with only STM32F042 and SAMD21E15 failing
  full-featured capacity; the four small AVR profiles build under canonical
  ARM64 but lack verified board/wiring profiles and remain not physically
  flash eligible. See [PHASE3M1_SAFETY_INTEGRATION_REVIEW.md](PHASE3M1_SAFETY_INTEGRATION_REVIEW.md)
  §6. These are explicit scope decisions, not hidden pass. **Owner decision:**
  accept unsupported scope or fund safety-qualified port.
* **MULTI-010:** `touch_status` mismatch (vendor true vs Fluidd false) on
  Ender-3 S1 Plus due SAVE_CONFIG `#*#` z_offset; cosmetic P3.
* **PRINT-013/019:** Moonraker history totals work live (48 s), but stock
  print-history/cloud reporting and total-time hooks are absent/partial; local
  vs cloud history parity unproven.
* **SYSTEM-020:** no rebuilt package contains current source; historical RC7
  packages are defective and must not be reinstalled. RC8 is intentionally
  unbuilt.

## 5. Actual results that are positive or preserved

* **Stock UI/backend presence:** stock `fluidd`, `mainsail`, `web`, `script`
  trees byte-identical; `fluidd-pad` differs only by one Phase 3F chunk;
  vendor Cython modules retained (only three one-byte port redirects).
* **Multi-printer core as repaired:** current live native endpoints return 200;
  current registry slot2/default2, `usb_serial_2`, port 7126 ready, status 1;
  ports 7125/7127/7128 cleanly disconnected; health true for the current
  (all-ready) fixture. Phase 3K live evidence remains valid for native
  `/machine` endpoints, status transitions, USB disconnect/reconnect, full
  reboot persistence and fail-closed batch guard, with source hashes matching
  live.
* **BootGuide/configs:** 45 ready + 4 migrated presets, 49 catalog configs
  load with real Klipper loader; canonical-target rollback, four-slot
  registration/delete/switch and helper closure covered by fresh baseline
  suite; V3 SE/KE and lasers explicitly excluded/fail-closed.
* **OTA/manual recovery:** offline OTA isolation tests pass; stock manual
  SWU/recovery resources remain; OTA policy/hosts/ThingsBoard port patches
  constrained to firmware upgrade paths, unrelated cloud modules not deleted.
* **Overlay/boot:** live ledger applied and manifest matches; Phase 3I
  migration/crash/rollback/trial tests pass; current live health/processes
  consistent.
* **Virtual SD path:** shared `/mnt/UDISK/.crealityprint/upload` across slots,
  Phase 3G tests pass; stock `~/gcode_files` behavior preserved via shared path.

## 6. Stop gates and proposed owner decisions

**Phase 3L stops here. Do not implement fixes, flash, reset or build RC8 until
the owner reviews this report.**

Proposed decisions (in order):

1. **Print fidelity scope (P1):** approve restoring stock power-loss resume,
   M600/SWAP_RESUME and the missing Creality Klipper lifecycle/cloud event
   hooks; or explicitly scope-exempt each and accept loss. Recommended: restore
   local-power-loss + material-break workflows first; decide cloud/LIDA/SLR
   separately with privacy/hardware gates.
2. **Health/trial policy (P1):** approve a design that keeps real Klipper
   failures visible/rolling back while treating a configured-but-disconnected
   printer as expected offline (and never hides busy/unknown). No silent
   weakening of `healthy` or batch guards.
3. **Unsupported scope (P2):** confirm V3 SE/KE unsupported, laser disabled,
   small-flash/AVR profiles fail-closed pending board qualification (reconciled
   in Phase 3M.1 §6), and any F103 64 KiB hardware claim conditional on
   supervisor verification.
4. **Release gate (P1):** approve remediation stage and only then a clean RC8
   rebuild from current source plus all approved fixes; do not reinstall
   defective historical RC7 packages. No RC8 build in Phase 3L.
5. **Physical test schedule (separately approved, per operation):** repaired
   live device idle/backup; power-loss/continue-print; M600/material-break;
   actual batch print with multiple idle printers; temperature/motion/thermal
   safety; camera/AI/SLR; four-MCU routing; factory reset/minimal SWU/FEL
   recovery. Each requires exact approved artifact/hardware/backup and an
   owner-operated or owner-supervised window. These remain unverified until
   performed.

## 7. Deliverables

* Updated [feature inventory](../artifacts/phase3l/feature-inventory.json)
  and [parity matrix](../artifacts/phase3l/feature-parity-matrix.csv)
  (113 rows, synchronized, 102 original rows retained plus 11 granular rows).
* [UI/API/native crosswalk and coverage counts](../artifacts/phase3l/ui-api-native-crosswalk.json).
* [Evidence index](../artifacts/phase3l/evidence-index.json) and sanitized
  `artifacts/phase3l/evidence/`.
* Updated [RC8 acceptance checklist](RC8_ACCEPTANCE_CHECKLIST.md),
  [remediation roadmap](REMEDIATION_ROADMAP.md), [project state](PROJECT_STATE.md)
  and this report.
* Audit-only probe code: [`revival/tools/phase3l_audit_checks.py`](../tools/phase3l_audit_checks.py).

**No source fix, deployment, device state change or RC8 build was performed in
Phase 3L.** The branch is committed and pushed for owner review; RC8 remains
unbuilt.
