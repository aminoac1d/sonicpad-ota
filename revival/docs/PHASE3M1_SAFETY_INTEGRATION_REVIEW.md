# Phase 3M.1 — Safety and integration review before physical acceptance

**Date:** 2026-12-29 (UTC)
**Branch:** `phase2d/native-builder-corrections`
**Baseline:** `279bf51e65c64992c42c0801e6e079775854375b`
**Scope:** offline implementation, fault injection and regression only.
**No device contact, live deployment, physical operation, MCU/hardware
action, firmware packaging or RC8/SWU/IMG build occurred.**

## 1. Verdict and what changed

Phase 3M.1 accepted the safety review's findings: the Phase 3M power-loss and
filament-swap compatibility implementation was not safe to deploy. It has been
replaced/refined as follows:

| Review requirement | Phase 3M.1 resolution |
|---|---|
| P0 failed resume must not start a new print | Recovery is now a transaction. Any invalid checkpoint, policy failure or exception at any stage calls `_abort_recovery()`: no file G-code is executed, active artifacts are quarantined as bounded evidence, heaters are turned off directly, `print_stats.state` is set to `error` with an actionable message, scheduled work is unregistered, and a new print requires an explicit user start. |
| P0 trustworthy checkpoint identity/consistency | Stock pair plus an integrity manifest; full file path/dev/ino/size/mtime/SHA-256, config path/hash/model/kinematics/MCU serial, slot, generation/pair id, executed GCodeMove state, limit/heater snapshot, policy digest and stock-file SHA-256. Checkpoints are captured on the reactor thread only at a complete-command boundary after motion queue drain and toolhead/G-code position agreement. No background writer thread. Torn/legacy/cross-slot/replaced-content/config/policy changes are rejected. |
| P0 geometry/motion/thermal safety | No fabricated homing: recovery performs real `G28` and verifies `homed_axes`; never calls `toolhead.set_position(... homing_axes=...)`. Only `cartesian` with exact policy model match and `safe_z_mm`/`clearance_mm` qualification is accepted. Delta, other kinematics, active bed mesh/other transforms, extra axes/multi-tool, unknown heaters/limits, laser configs and limits changes are rejected. Saved position must be inside verified limits and pass `saved_z + clearance_mm <= safe_z_mm`. |
| P1 M600 -> SWAP_RESUME workflow | Original UI trace corrected: the Fluidd-pad material-break dialog calls standard `printer.print.pause`/`resume` → preset `PAUSE`/`RESUME` macros (`PAUSE_BASE`/`RESUME_BASE`, park/lift/retract). `addConsoleEntry("M600")`/`("SWAP_RESUME")` only writes console display text; it does not send G-code. PAUSE/RESUME and user macros stay untouched. Optional stock `M600`/`SWAP_RESUME` are registered at `klippy:connect` only if no user command owns the name; conflicts are preserved/logged. `SWAP_RESUME` now performs an actual exactly-once resume when M600 state exists; cold/no-print/unhomed/script-failure/cancel cases are guarded/tested. |
| Compatibility loader and release-health integration | Runtime writes per-slot `klipper-compat-slotN.json` with patches, command status/conflicts, errors and PID. A rootfs marker requires verification only while the rootfs runtime is active (old fallback runtime is exempt). Health/trial fails when required status is missing or partial; expected-offline vs real-error/service-missing/busy/unknown semantics are retested. |
| Verification gaps: small-flash profiles | Reconciled: current 39 profiles = Phase 2C 38 + HC32F460. Canonical ARM64 vendor toolchain gives 36/38 build success; only STM32F042 (5,202 B) and SAMD21E15 (7,174 B) fail full-featured capacity. Four small AVR profiles failed only under Phase 2B x86 GCC 12.2.1 and build under canonical ARM64, but all non-Ender profiles remain not physically flash eligible due no verified board profile. Phase 3F limited-code-size candidates fit only the two ARM failures but remain disabled. No unsupported board enabled or safety feature removed. |

**No live change was made.** The live RC7 device still runs the older Phase 3K
overlay (including stale Qt adapter and no Phase 3M Klipper compat); deployment
requires separate owner approval. RC8 remains unbuilt.

## 2. Source references and exact reproduction

### 2.1 Pinned and stock sources used

* Klipper pinned source: `v0.14.0`, commit
  `c9559fa04ec6b11fb1a9a1610903546319fcf310`, archive
  `ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03`
  (`revival/mcu_builder/constants.py`).
* RC7 release tree used in tests:
  `/root/phase3h-rc7-build/lab/releases/rc7/klipper/klippy/extras/`
  `gcode_move.py`, `pause_resume.py`, `virtual_sdcard.py`, `print_stats.py`,
  `heaters.py`, `toolhead.py`, `klippy.py`, `reactor.py`.
* Stock Creality rootfs: official `V1.0.6.54.20` extraction
  `/root/phase2/official-1.0.6.54.20` (archive SHA-256
  `c3fe60aba85ce73b6cfcd98380608097932cafa54b8819fa40366fe21ab41293`).
* Original material-break UI: `usr/share/fluidd-pad/js/chunk-31668f64.54476b1e.js`
  (`handleConfirm`, `toPauseRestore`), `app.45351586.js` (`addConsoleEntry`,
  `printerPrintPause`, `printerPrintResume`), stock preset
  `printer_config/config/printer-Ender3s1plus-401.cfg` (`[gcode_macro PAUSE]`,
  `[gcode_macro RESUME]`).
* Pinned reactor semantics: `reactor.py` timer callbacks execute on the reactor
  thread; `klippy.py::_connect` invokes `klippy:connect` callbacks after config
  load. Phase 3M.1 saves checkpoints inside the copied upstream work-handler
  loop only, after `file_position` advances past a complete line, and only when
  `toolhead.print_time - mcu.estimated_print_time(now) <= 0.02` and
  `gcode_move.last_position` agrees with `toolhead.get_position()` within
  0.02 mm (using the current monotonic time, not the stale callback eventtime).
* Phase 3L unsafe prototype: old `phase3m_klipper_compat.py` (commit `f244302`)
  had background saver thread, basename-only match, regex XYZE/temperature
  scanning, delta branch, `toolhead.set_position(..., homing_axes=(2,))`
  fabricated confidence, fallback to byte 0 after any failure, and
  `SWAP_RESUME` no-op when `M600_state` existed. These are all removed/replaced.

### 2.2 Reproduction environment

Tests are offline temporary-fixture tests under WSL. Real pinned classes
`GCodeMove`, `PauseResume`, `VirtualSD`, `PrintStats` are loaded from the RC7
release tree; hardware effects are controlled mocks for `toolhead` motion,
heaters, MCU print clock and reactor timer scheduling. No real MCU, motion,
heating, camera, serial device, network or cloud service is touched.

```bash
cd revival/tools
PYTHONPATH=.. python3 -m unittest -v test_phase3m1_safety
```

Full offline regression:

```bash
wsl.exe -e bash /mnt/h/Ai\ projects/SonicPad/tmp/rc6_run_tests_v2.sh
```

Evidence logs are in `revival/artifacts/phase3m1/`.

## 3. Detailed safety design and failure behaviour

### 3.1 Transactional recovery and failed-resume abort (P0-1)

`_phase3m_work_handler` is a copy of the pinned RC7 `VirtualSD.work_handler`
with checkpoint hooks. At the start of a work-handler invocation:

1. If the VirtualSD start was a manual resume from `PAUSE`/`RESUME`, no
   recovery check is made (a single in-memory manual-resume marker is consumed).
2. Otherwise `_checkpoint_requested()` examines `print_switch.txt` and the three
   checkpoint artifacts:
   * print switch disabled → **no recovery requested**, normal upstream path;
   * no artifacts → **no recovery requested**, normal upstream path;
   * any artifact → **recovery requested**, run full validation.
3. Validation failure (legacy/torn state, policy disabled/invalid, mismatch,
   wrong slot, bad config/file/limits/heaters/kinematics/position, etc.) →
   `_abort_recovery()` and return `reactor.NEVER`; **the upstream work handler
   is never called**, so no file G-code runs.
4. A validated checkpoint runs `_run_recovery()`. Any exception at any stage
   (preheat, `G28`, safe-Z lift, XY move, lower Z, M400, fan restore, state
   restore, verification) is caught and routed to `_abort_recovery()`. There is
   no byte-zero fallback and no automatic new print.

`_abort_recovery()` performs:

* copy any existing stock pair + manifest into a bounded evidence directory
  `/mnt/UDISK/sonicpad/state/power-loss-recovery-failures/<utc>-<serial>-<pid>-<id>/`
  with `failure.json` (stage, reason, exception, file position) and retain the
  newest 5 directories; then remove active artifacts only after successful copy;
* unregister the active work timer, set `work_timer=None`, clear
  `must_pause_work` path transition by closing the current file, set
  `cmd_from_sd=False`;
* call `heaters.turn_off_all_heaters()` directly (no motion; fallback
  `TURN_OFF_HEATERS` only if the direct method is unavailable), so heaters are
  off even after partial preheat;
* set `print_stats` state to `error` with an actionable message beginning
  `POWER_LOSS_RECOVERY_ABORTED [stage]: ... Print stopped before executing file
  G-code; heaters commanded off; no automatic restart. Inspect the preserved
  checkpoint evidence, then start a new print explicitly.` It also emits a
  console raw line and logs the error;
* write a bounded single `power-loss-recovery-last-failure.json` summary.

The test suite injects failures at `M190`, `M109`, `G28`, safe-Z `G0`, XY
`G0`, and lower-Z `G0`, plus invalid checkpoint before preheat and an exception
during checkpoint write. Each asserts: no file `G1` executed, no completed
file lines, state `error`, heaters target 0, active artifacts removed, evidence
present, work timer `None`. A successful recovery asserts the first 8 file
lines are not re-executed and only the final line runs once.

### 3.2 Checkpoint identity and consistency (P0-2)

Files per serial (`usb_serial_N`):

* `<serial>_gcode_coordinate.save` — stock two-line coordinate file
  (`file_position`, `base_position_e`), validated as complete JSON lines.
* `<serial>_print_file_name.save` — stock-facing JSON (`file_path`, absolute
  flags, speed/extrude factors, fan, filament/duration).
* `<serial>_phase3m_checkpoint.json` — new integrity manifest; schema
  `sonicpad-phase3m-checkpoint/1`.

Manifest fields include:

* `generation`, `pair_id`, `created_utc`, `serial`, `slot`;
* config identity: real path, SHA-256 of `printer.cfg`, model header,
  kinematics, `[mcu] serial`, laser flag;
* qualification policy SHA-256 and safe-Z/clearance/retract values;
* complete file identity: real path, canonical `/root/gcode_files/<name>`,
  `dev`, `ino`, `size`, `mtime_ns`, full-file SHA-256;
* `file_position`, `completed_commands`, exact `gcode` state
  (`last_position`, `base_position`, `homing_position`, absolute flags, speed,
  `speed_factor`, `extrude_factor`), `limits`, `homed_axes`, active extruder,
  validated heater min/max/target snapshot, transform state, fan state;
* `stock_sha256` of the exact other two files.

Writers are serialized on the reactor thread; no background checkpoint thread.
`_write_checkpoint` writes three temp files (fsync) then replaces coordinate,
print-file, manifest in that order, manifest last. A power loss at any point
leaves missing/mismatched hashes → validation rejects. Tests simulate failure
on the second replace and confirm reject/no auto-start. The full-file SHA-256
is cached per unchanged `(path, dev, ino, size, mtime_ns)` while printing, so
the reactor thread does not re-read a large G-code file every interval; any
stat change invalidates the cache and re-hashes. Recovery/validation after a
reboot always hashes the file afresh because the new process has no cache.

Validation checks, in order: print switch/artifact presence; manifest
existence/schema/generation/pair; slot and serial; exact stock hashes (torn
pair); parse and cross-check stock vs manifest; full config identity; policy
enabled/digest/parameters; kinematics cartesian; file path + stat identity +
full SHA-256; position strictly inside file and at newline complete-command
boundary; live axis limits/extra axes/axis map/transform; live heater objects
and limits; saved GCodeMove state; saved XYZ inside limits; qualified safe-Z
clearance. Legacy state without the manifest is explicitly rejected. Copying
or renaming a file is rejected via realpath/dev/ino; content edit via SHA-256;
second printer slot by serial/slot; config change by config SHA-256;
policy change by digest/parameters.

Checkpoints are taken only when all of the following are true: print switch
enabled and policy valid; all axes homed; queue drained
(`print_time - estimated_print_time(now) <= 0.02`); G-code last_position agrees
with toolhead position (all four axes within 0.02); last completed line boundary
at `file_position`; valid finite state; recognized transform state (none or
inactive BedMesh only); known exact heater objects/limits; and safe-Z clearance
is valid for current Z. Otherwise no checkpoint is written; normal printing
continues without a false checkpoint. `_maybe_checkpoint` uses the reactor
monotonic clock, not the stale callback eventtime.

### 3.3 Geometry, motion and thermal safety (P0-3)

* Accepted kinematics: only `cartesian`; `[printer] kinematics` is read from
  the actual config and must match both policy and checkpoint. Delta and all
  other kinematics are rejected until separately qualified.
* Active mesh/skew/other move transform: rejected. Only `move_transform is
  None` or an inactive `BedMesh` (`z_mesh is None`) is accepted; state is
  recorded and compared.
* Multi-tool / extra axes: rejected; only exact single `extruder` +
  `heater_bed` heater objects, axis map `X/Y/Z/E -> 0/1/2/3` and
  `extra_axes == {"extruder": 3}` are accepted. Active extruder must be
  `extruder`.
* Limits: read from live `toolhead.get_status()["axis_minimum"/"axis_maximum"]`
  with finite, min < max checks; checkpoint stores them and resume requires
  exact equality. Saved XYZ must lie inside them. Safe-Z must be inside Z limits
  and at least `saved_z + clearance_mm`.
* Heater limits: no 300 °C fallback. Heaters must exist with numeric
  `min_temp/max_temp`; targets must be finite, nonnegative and within limits.
  Same objects/limits are required at resume; preheat uses standard `M190` bed
  wait and `M109` nozzle wait only for target > 0.
* Homing: recovery runs real `G28` and requires `homed_axes` to include XYZ
  before any XY motion. It never calls `toolhead.set_position` with fabricated
  homing axes (the only occurrence of the word is a comment). Safety Z lift
  and XY/Z moves are G-code `G0` commands with `M400` wait and final position
  verification.
* Coordinate state restore: restores saved absolute coordinate/extrude flags,
  speed/speed/extrusion factors, homing offsets and base offsets; computes
  relative E base from saved G-code E and current physical E with a bounded
  policy `resume_retract_mm` (default 0.2, must be 0..2).
* Laser: model/first-line laser detection is included in config identity and
  policy selection rejects laser configurations.
* Unsafe coordinate fabrication: no regex XYZE or regex temperature scanner is
  used for recovery. The removed Phase 3M `scan_xyze`/`scan_temperatures`
  code is gone.

### 3.4 Gate: qualification policy (disabled by default)

`/mnt/UDISK/sonicpad/state/power-loss-recovery-policy.json` must exist, be
regular, not group/world writable, schema
`sonicpad-power-loss-recovery-policy/1`, `enabled: true`, with a model entry
matching exact model + `kinematics: "cartesian"` and numeric `safe_z_mm`,
`clearance_mm` (>= 0), optional `resume_retract_mm` (0..2), optional
`checkpoint_interval_s` (0.25..30).

**Missing policy = automatic power-loss recovery disabled.** No checkpoint is
written; stale legacy artifacts instead fail closed on an explicit print. A
model-specific policy is owner provision after physical qualification of safe
clearance/homing/thermal behavior. The policy is deliberately not shipped
pre-enabled in Phase 3M.1 because no physical clearance/homing validation has
occurred yet.

## 4. M600 / SWAP_RESUME and original UI workflow (P1-4)

### 4.1 Corrected vendor UI trace

Stock Fluidd-pad `chunk-31668f64.54476b1e.js` material-break dialog:

* `handleConfirm`: if cancel → `printerPrintBreakHeater()`,
  `printerPrintCancel()`, `addConsoleEntry("CANCEL_PRINT")`; otherwise →
  `printerPrintPause()`, `addConsoleEntry("M600")`.
* `toPauseRestore`: if printing and not paused → same pause path; else →
  `printerPrintResume()`, `addConsoleEntry("SWAP_RESUME")`.
* `addConsoleEntry` is defined in `app.45351586.js` as only
  `this.$store.dispatch("console/onAddConsoleEntry", {message:t,type:"command"})`;
  it does not execute G-code.
* `printerPrintPause` dispatches `printer.print.pause`; `printerPrintResume`
  dispatches `printer.print.resume` → Klipper standard `PAUSE`/`RESUME`.
* The Ender-3 S1 Plus preset defines `[gcode_macro PAUSE]` with
  `rename_existing: PAUSE_BASE` and safe retract (`G1 E-{E}`), Z lift
  (`G1 Z{z_safe}`), and XY park (`G1 X{x_park} Y{y_park}`); `[gcode_macro
  RESUME]` extrudes `G1 E{E}` then calls `RESUME_BASE`. No stock presets define
  M600 or SWAP_RESUME (0/65 presets).

Thus the original UI material-break workflow is the PAUSE/RESUME macro path.
Our compat does not replace or intercept those commands, and the original
macros remain in charge of parking/temperature/relative extrusion. The static
UI/preset trace is in `artifacts/phase3m1/vendor-ui-trace.json`.

### 4.2 Conditional stock M600 / SWAP_RESUME compatibility

Optional stock commands are registered **only** during `klippy:connect`, after
all `[gcode_macro]` sections are loaded:

* if `M600` or `SWAP_RESUME` already exists in `gcode.ready_gcode_handlers`, the
  existing user command is preserved; status records `"existing"`, warning
  logged;
* otherwise our handler registers; status records `"registered"`;
* registration error is recorded as compatibility error and fails health
  requirement.

`M600` guards: active VirtualSD print required; refuses already paused, cold
extruder (`can_extrude` false), unhomed XYZ, non-finite/out-of-range park/lift
parameters, Z lift over verified max, unknown toolhead limits. It pauses first,
marks `is_paused=True` before maneuvers, **invalidates any active checkpoint**
(refusing the filament maneuver if invalidation fails), saves `M600_state` and
`PAUSE_STATE`, then executes the stock retract/lift/park/extrude sequence. If
any script fails, the job remains paused with saved state and can be
resumed/cancelled.
`SWAP_RESUME` calls the standard `PauseResume.cmd_RESUME` only when paused; with
`PAUSE_STATE` (or M600 fallback) it restores state and resumes SD exactly once;
a repeated call is a no-op. Candidate tests with real pinned `GCodeMove` /
`PauseResume` cover standard PAUSE→RESUME, M600→SWAP_RESUME, repeated swap,
cold/no-print/unhomed, cancel, script failure, and macro conflict preservation.
Mocked motion is a controlled toolhead; physical filament/extrusion acceptance
is still required.

## 5. Compatibility loader and health integration (P1-5)

`phase3m_klipper_sitecustomize.py` still fails soft enough for Klipper to
start upstream if installation errors, but now **failure is not invisible to
release health**:

* Patched module inits register `klippy:connect`; at connect, command
  registration/conflicts are resolved and
  `/mnt/UDISK/sonicpad/state/klipper-compat-slot<N>.json` is written with:
  `schema`, `ok`, `pid`, `slot`, `serial`, model, per-module `patches`,
  `commands`, `errors`, `updated_utc`.
* `ok` requires all three modules patched, no patch errors, and M600 +
  SWAP_RESUME each `registered` or `existing`. An existing handler or newly
  registered handler must be callable; otherwise registration is recorded as
  an error (so an empty/non-callable slot cannot count as a capability).
* Build installer writes `/etc/sonicpad-klipper-compat.json` requirement marker
  with rootfs `runtime` (e.g. rc7). Installation fails closed if
  `etc/sonicpad-release` cannot derive a runtime instead of defaulting to rc7.
  `health_supervisor.check_klipper_compat()`
  requires valid per-slot status **only while active release == rootfs
  runtime**. An old runtime fallback (e.g. active rc4 while rootfs runtime rc7)
  is exempt, preserving rollback compatibility. For the active runtime, it
  checks schema, ok, slot, serial, all patches, allowed command statuses, no
  errors, and that the reported PID is a live `klippy.py` process for that
  slot's `/tmp/klippy_udsN` (via `/proc/<pid>/cmdline`).
* `check_services` adds compat errors to `errors`; both `healthy` and
  `infrastructure_ok` require no compat errors. A missing/partial status
  therefore prevents a false trial commit/health pass.
* Existing expected-offline semantics are preserved: `healthy` stays false for
  expected offline; `infrastructure_ok` / `trial_eligible` are separate; real
  Klipper errors (even alongside an expected offline slot), missing service
  freshness, busy/unknown and a block rollback flag still prevent trial
  eligibility/rollback safely. Tests cover these combinations (6 health
  semantics + 3 compat/service gate tests).

No live device was touched; the rootfs marker/status gate will take effect
only on a future approved candidate deployment.

## 6. Small-flash profile reconciliation (verification gap 6)

Authoritative current sources: pinned Klipper v0.14.0
`c9559fa…`/`ab4d61a9…` in `revival/mcu_builder/constants.py` and
`source.json`; 39 current profiles in `mcu_builder/profiles.py`; Phase 2C
ARM64 vendor-toolchain run `artifacts/phase2c/arm64-coverage/all-profiles.json`
(38 profiles, 36 success, 2 failure); Phase 3F `small-flash-audit.json`
(STM32F042, SAMD21E15 limited candidates); `BOARD_ELIGIBILITY_MATRIX.md`
(canonical ARM64 vs Phase 2B x86 reference).

* **Current count:** 39 profiles = Phase 2C's 38 + `HC32F460` added in Phase
  3F (pinned Klipper `hc32f460_168m_pa7pa8`, Ender-2 Pro BootGuide
  offline-conditional generated). HC32F460 was not part of the Phase 2C
  36/38 verdict; its full coverage is separate.
* **Canonical ARM64 build coverage (38 profiles):** 36 success / 2 fail.
  Failures are only `STM32F042` (5,202 B overflow) and `ATSAMD_SAMD21E15`
  (7,174 B overflow). These are **feature-capacity exclusions** of the default
  full-featured profile.
* **Phase 3F limited-code-size candidates:** both STM32F042 and SAMD21E15 fit
  with the upstream-proven limited option set, but are **not enabled** because
  neither is a verified BootGuide board and no board wiring/safety manifest
  exists. This is not a general license to remove features.
* **AVR small profiles:** `ATmega32U4`, `ATmega328P`, `ATmega328`, `ATmega168`
  failed under Phase 2B x86 Debian GCC 12.2.1 but **build successfully** under
  the canonical ARM64 vendor toolchain (Phase 2C 36/38). They are **not
  physically flash eligible** because no verified board/wiring profile exists;
  this is a **board-validation exclusion**, not a capacity failure.
* **Physical eligibility:** only the Ender-3 S1 Plus F401 8 MHz/64 KiB/USART1
  profile has a verified board profile; `actual_hardware_validated` is false
  for all profiles. No unsupported board is enabled.
* **Correction to Phase 3L:** SAFETY-006 / earlier narrative that said "six
  small-flash profiles remain fail-closed" conflated the Phase 2B x86 six
  build failures with current canonical coverage. The parity matrix row was
  corrected; the four AVR build successes are distinct from physical-flash
  eligibility. No feature or safety gate was removed.

Machine-readable reconciliation: `artifacts/phase3m1/profile-reconciliation.json`.

## 7. Offline tests, logs and mocked-vs-real boundaries

Final offline results:

* **221 tools tests OK (skipped=1)** — includes 28 new Phase 3M.1 tests;
* **24 routing-proxy tests OK**;
* real pinned Klipper catalog loader **49/49 ready/migrated catalog configs
  OK** (unchanged; run again after changes);
* new Phase 3M.1 suite uses real pinned classes:
  `GCodeMove`, `PauseResume`, `VirtualSD`, `PrintStats`; controlled mocks:
  toolhead position/limits/homing, heaters, MCU print clock/serial, reactor
  timer scheduling, temporary UDisk file I/O, static vendor UI reference.
* Not tested: physical motion/heating/filament/power loss, actual MCU/Jinja
  macro execution, live deployment, RC8 packaging, camera/AI/cloud.

Evidence files under `revival/artifacts/phase3m1/`:
`offline-validation.json`, `phase3m1-unit-tests.log`,
`phase3m1-full-suite-tools.log`, `phase3m1-routing-proxy.log`,
`phase3m1-real-klipper-catalog.log`, `profile-reconciliation.json`,
`vendor-ui-trace.json`, `source-hashes.json`, `output-file-notes.md`.
The updated 113-row matrix is `artifacts/phase3l/feature-parity-matrix.csv`
with `PHASE3M1` evidence IDs added.

## 8. Proposed supervised physical acceptance protocol (Phase 3N — not executed)

Every step requires separate explicit owner approval; use backed-up, idle
hardware, and no real batch/automation until each gate passes.

1. **Deployment preflight:** verify exact approved candidate hash/manifest,
   owner data backup + restore check, all slots idle/known, recovery resources
   (USB SWU/FEL) and stock recovery path available. Check Klipper compat
   status file per active slot; `ok=true` and live PID matches; fail deployment
   if health/compat gate is not green. Do not use historical defective RC7.
2. **Baseline standard flow:** with `print_switch` and any policy absent
   (recovery disabled), print a small test object; standard local/web start,
   standard PAUSE→RESUME macro (park/lift/retract, explicit resume, no double
   extrusion or lost position), cancel, and normal completion. Verify no
   checkpoint files are written when policy is disabled.
3. **Optional M600/SWAP_RESUME (only if enabled):** on a heated test print,
   invoke M600 explicitly via console or controlled test; verify panel shows
   paused, retract/lift/park is bounded, extrude/load is safe, SWAP_RESUME
   resumes exactly once; test repeated swap, pause/cancel/runout and a forced
   script failure. Check user macro conflicts are reported, not overwritten.
4. **Policy qualification and checkpoint capture:** with an owner-approved,
   non-group/world-writable policy (`safe_z_mm`, `clearance_mm`) for Ender-3 S1 Plus, run a
   controlled short print with hard camera/power monitoring; verify a manifest
   + stock pair appear only at complete commands, no background thread, bounded
   files, no effects on normal print. Confirm safe-Z clearance on the actual
   geometry before any power interruption.
5. **Recovery fault injection (controlled, no file deletion):** first test
   validation abort by making the checkpoint invalid in a disposable copy
   (e.g. tamper manifest) and confirm job stops with no G-code, heaters off,
   error visible, evidence copied, explicit new start required. Test each
   exception boundary with the real machine only after offline mocks pass.
6. **Supervised power-loss test:** interrupt power only on an approved test
   print at a known low-risk point, with camera/power control and an operator
   at the machine. On reboot, verify the native continue prompt/API, then
   verify homing (real G28), safe Z lift, XY travel, lower to saved Z and
   exactly-once continuation; abort immediately on any unexpected movement,
   heater behavior, error, or position mismatch. Record photos/logs and
   evidence dir. If any gate fails, remove policy (auto recovery disabled) and
   retain evidence; do not retry unattended.
7. **Regression/rollback:** after physical tests, verify power-cycle, USB
   disconnect/reconnect, clean finish, normal non-recovery path, factory-reset
   backup expectations and fallback release health; remove/rotate diagnostic
   evidence within bounded policy.
8. **Release:** only owner acceptance of physical results enables a policy
   file/deployment and a separate RC8 packaging phase; release must never
   pre-enable a model without completed gates.

## 9. Stop state

Phase 3M.1 is an offline milestone only. No device contact, live deployment,
physical operation or firmware packaging occurred. The branch is committed and
pushed for owner review; owner approval is required before Phase 3N or RC8.
