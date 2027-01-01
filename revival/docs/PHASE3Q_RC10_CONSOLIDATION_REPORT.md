# Phase 3Q — RC10 consolidated corrective candidate report

**Status:** private RC10 `1.0.6.54.30-rc10` built, audited and rehearsed
offline; **NOT installed, NOT flashed, NOT released and NOT physically
accepted**. This is an **offline GO for owner review and separately approved
physical validation only**. RC9 live remains **NO-GO**: at the last Phase 3P
read-only snapshot the installed rootfs was RC9 on slot B while the effective
runtime was RC8 fallback, the configured printer was paused/shutdown with the
CH341 USB MCU absent, and no RC10 live claim is made here.

**Branch / source:** `phase2d/native-builder-corrections`.
Plan baseline `ce7e359b622f93f94ea40e9054b8299858b25237`; remediation commits
`7cf6265c2c23db647b7335888aa6b57ca66a3555` and
`5100d2c2b4306f7a6094342521a90b82be7e32f6`; this report, matrix, ledger and
evidence are the following documentation/evidence commit on the same branch.
**No live device contact, USB operation, install, flash, reboot, reset,
printer command, G-code, cloud access, credential change or public release
occurred in Phase 3Q.**

## 1. Result

RC10 addresses the four owner-reported regressions and the boot/identity
lifecycle defects, then adds all feasible safe offline corrections found while
reviewing the 120-row matrix and wiring/gap reports.

| Area | RC10 corrective result |
|---|---|
| P0 boot lifecycle / identity (SYSTEM-006/021/022) | Generation-aware `runtime-ready` with `boot_id`; readiness invalidated early and gated for every managed consumer; activation moved after seed/migrations/BootGuide and before readiness; stale-boot trial traffic rejected/quarantined; trial requires `start_uptime`; commit/rollback refresh identity; `runtime-identity.json`, `health.json` installed/effective/mismatch/rejection fields and read-only `/sonicpad/runtime-status`. |
| P1 upload + print (PRINT-002/020, FILES-006/008) | Explicit `print=true` start failure now returns HTTP 409 naming effective slot/port and start error instead of silent 201; upload-only unchanged; response reports `print_started`/`print_queued`/`print_slot`/`effective_slot`; no cross-slot redirect; shared gcode root retained. |
| P1 Sprite / stock extruder settings (UI-012, CAL-006/007) | Fixed original Fluidd-Pad stale `rotationDistanceValue` submission; restored four stock Moonraker `/printer/*extruder*` endpoints and four Klipper webhooks with validation, idle/busy guard and SAVE_CONFIG autosave persistence. |
| P1 M25 / Resume (PRINT-003/021/022) | Active virtual-SD `M25` routes through `PauseResume.cmd_PAUSE` with saved state, `is_paused`/`sd_paused`, checkpoint invalidation and local pause event; RESUME when not paused returns a visible command error; no auto-resume after shutdown/MCU loss. |
| Secondary offline corrections | RC9 overlay desired/helper shadow hashes added for upgrade compatibility; multiprinter daemon waits for current-release + current-boot readiness; RC10 audit/package schemas; real packaged ARM64 nginx route verified; stock-only discovery/history helper endpoints confirmed; RC10 target accepted by BootGuide/compat shims. |
| Matrix review | All **120** rows reviewed and retained; **13** rows fixed offline, **44** retested offline, **25** unchanged/static, **25** hardware-gated, **6** vendor-blocked, **2** safety-deferred, **1** policy-disabled, **2** N/A, **2** unchanged-offline. |

### RC10 matrix counts

`feature-parity-matrix.csv` retains every Phase 3P ID and column and appends
`rc10_status`, `rc10_evidence_type`, `rc10_priority`, `rc10_disposition`,
`rc10_reproducible_test`, `rc10_notes` and `rc10_commit`.

| Assessment | Count |
|---|---|
| PARTIAL | 92 |
| PASS | 9 |
| UNTESTED | 12 |
| FAIL | 3 |
| UNSUPPORTED | 1 |
| INTENTIONALLY_DISABLED | 1 |
| N/A | 2 |
| **Total** | **120** |

Disposition counts: fixed_offline 13; retested_offline 44; unchanged_static 25;
hardware_gate 25; vendor_blocker 6; safety_deferred 2; unchanged_offline 2;
policy_disabled 1; not_applicable 2.

The nine PASS rows are all **offline** (`MULTI-007/009`, `FILES-005`,
`SYSTEM-005/016/020`, `SAFETY-004/007/008`); none is a physical acceptance
claim. Remaining FAIL rows are `CAM-006/007/008` (absent proprietary
cloud/AI/LIDA/SLR components and motion-entangled vendor hooks); `CAL-009`
remains UNSUPPORTED; `SAFETY-005` remains intentionally disabled. The full
per-row evidence, reproducible test and remaining gate are in the matrix and
`remediation-ledger.csv`.

## 2. What changed

### 2.1 Boot lifecycle, readiness and truthful identity

RC9's live failure was ordering and identity, not a timeout shortage: old
release processes started before trial activation/readiness, and the stale
marker plus health freshness prevented the trial from ever becoming eligible.
RC10 changes the lifecycle:

* `phase3q_boot.py` adds a generated `boot_gate.sh` used by all managed init
  scripts. A ready marker is valid only when both `release=releases/<current>`
  and `boot_id=<current kernel boot_id>` match. Old markers are removed early
  in `runtime_boot.sh`; every consumer waits for the current generation rather
  than merely for the marker's existence.
* `runtime_boot.sh` performs seed/install, migrations and BootGuide work before
  the transactional activation point; the previous ordering that allowed
  stale services to start is removed.
* Trial markers carry `boot_id`. `runtime_manager.boot_activate` rolls back a
  stale trial whose `boot_id` differs; `health_supervisor` ignores/quarantines
  stale-boot trials, requires trial `start_uptime`, and records installed
  rootfs, effective runtime, fallback, mismatch and rejection in `health.json`.
* Commit/rollback refresh `runtime-ready` and `runtime-identity.json`;
  `sync_runtime_ready` writes `release`, `seed_version`, `boot_id` and time.
  The installed rootfs version is never used to hide an effective fallback.
* `phase3q_rc10_patches.py` adds a read-only nginx location
  `/sonicpad/runtime-status` aliasing `runtime-identity.json` on every UI
  server block with `Cache-Control: no-store`. The stock vendor
  `machine_version`/OTA contract is not rewritten.

Final-rootfs offline rehearsals verified factory-reset/stale-marker commit,
RC8-fallback and RC9-fallback trials with rejection markers, and reboot
staying on the fallback. A full overlay rehearsal on the final rootfs passed
7/7 migration/conflict cases. These are disposable chroot/overlay experiments;
native procd/PID1 cold boot, physical A/B bootloader switching and owner
acceptance remain mandatory gates.

### 2.2 OrcaSlicer / Moonraker upload + print contract

The stock port-80 → slot-1 mapping remains unchanged for compatibility. The
owner's configured printer is slot 2 at Moonraker port **7126**; RC10 documents
the explicit per-printer host/port and makes wrong-slot failures visible:

* `phase3q_runtime_patch.patch_file_manager` is applied to the pinned Moonraker
  `file_manager.py`. Upload-only remains HTTP 201 with `print_started:false`.
  When `print=true` cannot start or queue, the durable upload still exists,
  but Moonraker returns HTTP 409 naming effective slot, effective port
  (7124+slot) and the start error. Successful/queued responses include
  `print_started`, `print_queued`, `print_slot`, `effective_slot` and
  `print_error` when applicable.
* A two-instance real Moonraker lab (slot 1 unconfigured on 7125, slot 2 real
  Klipper/Moonraker on 7126, shared gcode root) proved: upload-only did not
  start; slot-1 wrong-slot upload+print returned 409 naming "slot 1"/"7125"
  and the file was visible on slot 2; slot-2 upload+print returned 201 and
  started exactly on slot 2; a second upload+print while slot 2 was printing
  returned 409. No cross-slot automatic redirect is implemented.
* All four instances share `/mnt/UDISK/.crealityprint/upload`; per-instance
  identity now follows the actual Moonraker instance config/data path instead
  of inference from the last touchscreen selection. Physical four-instance
  OrcaSlicer and owner profile confirmation remain gates.

### 2.3 Sprite extruder and stock extruder settings

Two separate defects were involved: the original UI submitted a stale
rotation-distance value, and the pinned Klipper/Moonraker lacked the stock
creality extruder API endpoints.

* `phase3q_rc10_patches.patch_sprite_ui` corrects the original Fluidd-Pad chunk
  expression from `rotation_distance:this.rotationDistanceValue` to
  `rotation_distance:this.rotation_distance`; it is idempotent and verified by
  unit test and audit.
* `phase3m_klipper_compat.py` restores
  `set_extruder_rotation_distance`, `set_extruder_gear_ratio`,
  `extruder_rotation_distance` and `extruder_gear_ratio` on the pinned Klipper
  webhook API. Values are numeric-checked and bounded; setters require an idle
  state (printing/paused rejected) and stage autosave via
  `configfile.set(...)` so SAVE_CONFIG produces a backup and atomic readback.
  Getter semantics return pending/config values.
* `phase3q_runtime_patch.patch_klippy_apis` restores the four corresponding
  Moonraker stock routes. The original UI's JSON-RPC action map reaches them.
* A real pinned-Klipper/Moonraker lab on the final rootfs proved: initial
  getters; set rotation `7.5` and gear `1:1`; pending readback; invalid zero,
  non-numeric and zero-gear rejection with no value change and **no Klipper
  shutdown**; SAVE_CONFIG backup and restart readback (`rotation_distance =
  7.5`, `gear_ratio = 1:1` in the autosave block); setters rejected while a
  job was printing.
* A test-discovered defect was fixed during this milestone: raising plain
  `ValueError` from a Klipper webhook caused Klipper to shut down. All
  validation/staging errors now raise `self.printer.command_error`, which the
  real webhook loop maps to a visible HTTP 400 without shutdown.

Pressure advance and unrelated calibration fields are not rewritten by this
fix. Physical extrusion/calibration motion is still an owner gate.

### 2.4 M25 pause/resume and truthful errors

The live failure was that stock VirtualSD `M25` stopped the work timer without
entering `pause_resume` state, so touchscreen/Moonraker Resume returned HTTP
200 while Klipper logged “Print is not paused, resume aborted”.

* `phase3m_klipper_compat.py` routes an active virtual-SD `M25` through
  `PauseResume.cmd_PAUSE(gcmd)`, preserving stock behavior when no
  `pause_resume` module or active virtual-SD print exists. The real
  PauseResume path sets `is_paused`/`sd_paused`, saves `PAUSE_STATE`, clears
  the active checkpoint and emits the local pause event.
* `cmd_RESUME` raises a visible `command_error` when the job is not paused
  instead of returning a misleading informational success.
* The real pinned-runtime lab proved: M25 enters paused state with
  `is_paused=true`; standard RESUME continues at the saved position; a second
  invalid RESUME returns HTTP 400 and does not restart the SD stream; standard
  manual PAUSE/RESUME/cancel work; local events record `print_pause` and
  `print_resume`.
* `PRINT-022` now has a visible invalid-resume error contract, truthful
  shutdown/job state and no automatic resume after MCU/power loss. The physical
  CH341 USB disconnect and paused job 000009 disposition remain separate owner
  actions.

### 2.5 Additional findings and corrections

* RC9 overlays: all 18 RC9 managed-file desired hashes plus both helper hashes
  were added to the compatible known-shadow lists. Final-rootfs overlay
  rehearsals accepted clean, RC9, RC7, phase3k-live, RC6 and RC4 routing-proxy
  layers (7/7 including unknown-custom conflict fail-closed).
* Multiprinter daemon: `_daemon` now waits (bounded 330 s) for a valid
  current-release + current-`boot_id` readiness marker before publishing
  statuses. This prevents an old upper-overlay init script from starting the
  daemon against stale markers before RC10 activation.
* Stock contracts inventory: compared endpoint registrations between stock
  Moonraker and RC10. The only stock-only routes were the four extruder routes
  (restored in `klippy_apis.py`) plus `/machine/multi_machine`,
  `/machine/get_machine_info` and `/server/history/list_objs`, which are
  supplied by the existing Phase 3K/M.2 compatibility modules and verified by
  their tests. No new missing stock route was found in that inventory.
* Camera/SLR/LIDA inventory: stock rootfs/runtime contain `gphoto2` and
  `ffmpeg`, but no `mjpg-streamer` executable while nginx has mjpgstreamer
  upstreams; stock `virtual_sdcard.py` contains LIDA localhost service hooks
  and SLR/gphoto capture/timelapse move code entangled with motion. These
  proprietary cloud/hardware paths were not enabled or recreated with
  unvalidated substitutes; CAM-006/007/008 remain FAIL/vendor-blocked.
* Packaged nginx: `phase3q_nginx_lab.py` ran the stock ARM64 nginx binary in a
  disposable chroot/loopback namespace. `nginx -t` passed; all six UI server
  blocks (80, 8000, 8819, 8012, 8013, 8014) served packaged HTML and returned
  the fixture `runtime-identity.json` through `/sonicpad/runtime-status` with
  `application/json`, `no-store`. This validates configuration/routing, not a
  physical browser or vendor Qt UI.

## 3. Final RC10 packages and hashes

All artifacts were built offline from the official 1.0.6.54.20 inputs and the
audited private runtime bundle. Private outputs remain under
`H:\Ai projects\SonicPad\artifacts\phase3c\private\rc10` (outside Git).

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| `rootfs-rc10.sqsh` | 490,536,960 | `32d517f141c17bac1a1109aad19318c81c3f057e4e0fd1254546cd698e97c8ab` |
| `release-rc10.tar.gz` | 103,286,831 | `4657003dc2e41a724418abd62beb50ea068ab8edf9c261ed148e5369dd66aa7f` |
| Full SWU `t800-sonic_lcd-ab_1.0.6.54.30.swu` | 502,526,464 | `371df3f7bbca21bcb334cc6e98fbb01a9ac3734e3c3c4037d161606a1aef1605` |
| Minimal SWU `t800-sonic_lcd-ab_1.0.6.54.30.swu` | 501,510,144 | `396693b7d981dd4d0e406f775eb4f221ed6e4483561d3c40cd90b2fd25a87d73` |
| PhoenixSuit IMG `t800-sonic_lcd_uart0-1.0.6.54.30.img` | 1,010,483,200 | `26ea7014c7305737538627b623be938f6ad2cb96f9d24cf1b2b7aebcb68f46ed` |
| Full `config.ini` | 195 | `6ce4f9f7414542fada284b56c4c0b31b528140f4b9e0dc4322e7ea65cab61c6a` |
| Minimal `config.ini` | 195 | `53e638ef75a1cbf11e95d6dbe2bb08a15db988b65d04cf1459bc9b0045bc2b9f` |

Manifest schemas: rootfs `sonicpad-phase3q-rc10-rootfs/1`; full/minimal SWUs
`sonicpad-phase3q-swu/1` and `sonicpad-phase3q-swu-minimal/1`; IMG
`sonicpad-phase3q-phoenix-img/1`. Both SWUs use the untouched stock
`swupdate --check` loader successfully (see manifests). The full SWU includes
the official U-Boot write; the minimal SWU omits only the U-Boot write. The
IMG is a standalone factory/recovery image that overwrites both slots and
boots slot A; it is not a rollback-preserving update.

The private bundle layout mirrors RC9:
`full/config.ini` + full SWU; `minimal/config.ini` + minimal SWU;
`img/…img`; `rootfs/rc10.sqsh` + `rootfs/release-rc10.tar.gz`;
`evidence/`; and `SHA256SUMS` covering every private file. Matching
`config.ini` files must not be mixed between variants.

## 4. Offline validation

| Validation | Result |
|---|---|
| Tools full suite (after RC10 code and tests) | **273 tests OK (skipped=1)**, 51.39 s — includes 9 new `test_phase3q_rc10` tests and updated M25/safety/RC8-version tests |
| Routing-proxy suite | **24 tests OK**, 3.97 s |
| Real pinned Klipper catalog loader | **49/49 ready/migrated configs OK**, 21.24 s |
| `test_phase3q_rc10` | **9/9 OK** |
| Final-rootfs overlay rehearsals | **7/7 OK**: clean-empty, RC9 packaged, RC7 packaged, phase3k live, RC6 packaged, RC4 routing-proxy, unknown-custom fail-closed |
| Final-rootfs runtime rehearsals | **3/3 OK**: `factory_reset_stale_ready`, `rc8_fallback_to_rc10`, `rc9_fallback_to_rc10`; see `rc10-runtime-rehearsals.json` for exact boot/reboot times and markers |
| Real Klipper/Moonraker M25 lab | **PASS** (48 s) — M25 pause state, snapshot RESUME, invalid-resume 400/error, standard pause/resume/cancel, local pause/resume events |
| Real Klipper/Moonraker extruder lab | **PASS** (42 s) — stock get/set, Sprite 7.5 / 1:1, invalid rejection without shutdown, SAVE_CONFIG backup/restart readback, busy-print rejection |
| Two-slot real Moonraker upload lab | **PASS** (54 s) — upload-only, wrong-slot 409 with slot/port, shared file visibility, slot-2 start, busy-slot 409 |
| Packaged ARM64 nginx lab | **PASS** (1 s) — config test, six UI blocks serve packaged HTML, runtime-status alias returns fixture identity JSON with no-store |
| Final offline audit | **PASS (`AUDIT_RC=0`)** — rootfs/overlay/helpers/OTA/TLS/BootGuide/Sprite UI/M25/extruder/multiprinter checks and package schemas/hashes |
| Release leakage scan | **PASS** — 21,720 of 21,765 files scanned (45 large skipped), **0 unresolved**; 5 benign stock `private_key` pattern hits in stock libraries |

The runtime rehearsals use extracted rootfs/overlay/chroot and controlled
host-MCU/PTY/QEMU fixtures; they are not physical procd/PID1, bootloader,
eMMC, MCU or heater/motion tests. The real-component labs are also offline
fixtures, not physical printing.

## 5. Remaining gates and blockers

### Physical / owner gates (not offline-resolvable)

* Owner must confirm the physical machine is safe/cool, inspect/reseat the
  CH341 USB MCU connection when safe, and explicitly dispose of the >11 h
  paused job 000009; no auto-resume or blind second flash. Read-only verify
  idle/ready and backups before any flash.
* Separately approve actual RC10 USB SWU installation and cold boot; verify
  slot branch, RC10 marker, trial/commit, no stale rejection marker,
  `runtime-ready` with current `boot_id`, health identity showing installed and
  effective RC10 with no fallback/mismatch, and 15-minute stability.
* Owner-supervised OrcaSlicer upload+print on the explicitly selected printer
  host port **7126** for slot 2; verify wrong-slot 409 visibility, upload-only
  non-start, busy behavior and exactly-once start.
* Touchscreen Sprite/DIY/MK8 save/readback with backup and reboot; supervised
  M25-inserted pause + touchscreen Resume; standard PAUSE/RESUME/cancel;
  M600/SWAP/material-break and runout; homing/motion/heating/thermal safety;
  fans/PID/calibration/input shaping; physical multi-printer/batch and
  disconnect/reconnect.
* Factory reset and PhoenixSuit/FEL IMG recovery require separate destructive
  approval after verified off-device backups.
* Original vendor Qt UI, vendor backend and builder Generate/Export were not
  launched in the RC10 integrated lab. Packaged nginx and Moonraker/Klipper
  were exercised for real; prior static/portable-shell/BootGuide tests remain,
  and physical owner UI/builder/board-flash checks are still required.
* Cameras/multi-camera hardware, BLTouch/probe, thermal/endstop safety,
  accelerometer, USB storage, Ethernet/Wi-Fi, SSH and LAN browser/mobile
  behavior remain physical or security-policy gates.

### Genuine technical / dependency blockers

* `CAM-006/007/008`: Creality cloud/AI, LIDA first-layer/flow detection and
  SLR/gphoto motion/timelapse hooks depend on absent proprietary services
  and/or hardware. The stock hooks are embedded in VirtualSD print motion and
  were not enabled or approximated with unvalidated motion. Local stock
  timelapse/saveFramesZip compatibility remains intact; physical camera
  streaming is also blocked by the absent mjpg-streamer executable and camera
  hardware.
* `CAL-009`: V3 SE/KE `prtouch_v2` / `z_compensate` / GD32F303 workflow remains
  unsupported; no validated vendor firmware/pin map is available. No new
  board/flash eligibility was granted. Small-flash profiles remain limited to
  upstream-proven candidates.
* `SAFETY-005`: laser modes remain intentionally disabled pending dedicated
  safety/hardware acceptance.
* `PRINT-011`: automatic power-loss resume remains disabled pending separate
  safety/model qualification; checkpoint rejection tests pass and RC10 does
  not add auto-resume.
* Legacy kernel/Qt/Python and LAN HTTP/API/SSH/adbd exposure remain as stock.
  No active nginx TLS termination/certificate is configured; TLS/cert/auth and
  recovery-access changes require owner network/security policy and were not
  applied blindly. OTA isolation remains enabled and cloud was not contacted.
* RC9 historical packages remain defective/NO-GO and are not reinstalled;
  historical RC8/RC9 evidence and bundles were preserved.

## 6. Evidence

* [feature-parity-matrix.csv](../artifacts/phase3q/feature-parity-matrix.csv),
  [parity-summary.json](../artifacts/phase3q/parity-summary.json) and
  [remediation-ledger.csv](../artifacts/phase3q/remediation-ledger.csv)
* [evidence-index.json](../artifacts/phase3q/evidence-index.json)
* [RC10 acceptance and recovery guide](RC10_ACCEPTANCE_AND_RECOVERY_GUIDE.md)
* [Phase 3Q plan](PHASE3Q_RC10_CORRECTIVE_PLAN.md)
* Sanitized build/audit/scan/lab/rehearsal/test records under
  `revival/artifacts/phase3q/`

**Verdict:** **Offline GO for owner review and separately approved physical
validation only.** This is a private acceptance candidate; it does not declare
full original feature parity, authorize flashing/factory reset/FEL recovery,
or supersede the mandatory physical gates above.
