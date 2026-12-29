# Phase 3M.2 — Local Creality feature parity and integration report

**Date:** 2026-12-29 (UTC)
**Branch:** `phase2d/native-builder-corrections`
**Plan:** [PHASE3M2_LOCAL_FEATURE_PARITY_PLAN.md](PHASE3M2_LOCAL_FEATURE_PARITY_PLAN.md)
**Baseline:** `b03e9af191d037e31ffbf59cd66e59966ee0cec9`
**Scope:** offline implementation, fixtures, static contract checks and
regression only. **No live device contact, deployment, camera/AI/cloud access,
physical printer operation, MCU flash, factory reset or RC8/SWU/IMG packaging
occurred.**

## 1. Verdict and what changed

Phase 3M.2 implemented the safe local parts of the remaining Creality feature
contracts and kept the unsafe/hardware-dependent parts explicitly gated:

| Plan area | Result |
|---|---|
| Stock contract reconciliation | All 13 original Phase 3L FAIL rows reconciled (table below); stock UI, compiled vendor backend, Klipper event producers, Moonraker history, camera/LIDA/SLR routes and timelapse assets traced to file/line or binary-string evidence. |
| Local history/lifecycle | Added local-only lifecycle/event bridge (601/602/603/605/606/607/701 and local-log events), per-slot bounded event spool, stock `extras.tool` compatibility API, mock-only transport hook, stock `/server/history/list_objs` alias, stock full-window history count, and per-slot derived `printerN_totaltime`. Moonraker SQL history remains the only history store. |
| Camera/timelapse/SLR | Verified vendor camera/timelapse asset and nginx route preservation and Moonraker timelapse byte-identity; fixed the inherited `saveFramesZip` `NameError` through a minimal compatibility patch; added synthetic-frame ZIP/error tests. Stock VirtualSD/SLR motion and gphoto capture remain disabled/blocked. |
| LIDA/AI | Did not enable automatic pause, flow changes or motion. Explicit capability status reports unavailable/blocked hardware/AI; preserved stock backend is missing required AI/laser plugins and hardware. |
| Cloud/lifecycle bridge | Local diagnostic effects are restored; external Creality transport is disabled and no network/pipe/vendor HTTP code exists in the bridge. Mock transport tests prove payload capture without egress. |
| Cross-cutting safety | Phase 3M.1 recovery is preserved and still disabled by default. Checkpoint config identity now hashes the full include closure (macros/homing/mesh/geometry files), rejecting closure/content/missing/recursive/conflicting changes. Previous pause/resume/M600/health/fallback/overlay tests remain green. |
| Small-flash / V3 SE/KE | No status changed. Corrected 36/38 canonical ARM64 coverage, two capacity failures, four AVR build-only profiles and board-validation exclusions are retained; separate research backlog below. |

## 2. The 13 original Phase 3L FAIL rows

Baseline comparison used `3764b77` (Phase 3L published matrix), not the current
already-remediated inventory.

| Row | Original | Current | M2 evidence / remaining gate |
|---|---|---|---|
| MULTI-009 | FAIL | **PASS (offline)** | Phase 3M/3M.1 expected-offline vs real-error fix retained; full suite revalidated; live trial rehearsal remains owner gate. |
| PRINT-006 | FAIL | **PARTIAL** | PAUSE/RESUME macro workflow and optional M600 compatibility retained; physical filament test pending. |
| PRINT-010 | FAIL | **PARTIAL** | Runout/material-break path retained; physical runout test pending; cloud reporting remains local-only. |
| PRINT-011 | FAIL | **PARTIAL** | Phase 3M.1 transactional recovery retained; M2 adds full configuration include-closure identity. Recovery default-disabled; physical recovery and policy qualification remain. |
| SETUP-014 | FAIL | **PARTIAL** | Current Qt adapter and install drift fix retained; M2 installers verified; deployment/live F103 test pending. |
| MULTI-010 | FAIL | **PARTIAL** | `SAVE_CONFIG` `#*#` z_offset fix retained; live touch_status recheck pending deployment. |
| PRINT-017 | FAIL | **PARTIAL** | Optional M600→SWAP_RESUME exactly-once behavior retained; physical swap test pending. |
| PRINT-018 | FAIL | **PARTIAL** | M2 restores local lifecycle/diagnostic event bridge and mock transport; real Creality cloud reporting remains disabled pending owner privacy/account decision. |
| CAM-006 | FAIL | **FAIL (blocked)** | AI failure detection not enabled. Preserved vendor stack lacks `plugins.ai_app_laser`, `ai_test_flow_detect`, `laser_xy_cal`, `orbbec`; no `/dev/ttyLaser`/AI hardware. Capability status explicitly says blocked/unavailable. |
| CAM-007 | FAIL | **FAIL (blocked)** | Stock SLR/gphoto Klipper hooks not restored: they inject unqualified hardcoded motion, block the reactor and spawn unjoined threads; no SLR hardware. Moonraker timelapse export bug fixed separately. |
| CAM-008 | FAIL | **FAIL (blocked)** | LIDA first-layer/flow Klipper triggers remain absent; stock trigger logic can send `G28`/`PAUSE` and has unbounded waits/one-shot state. No unvalidated AI-driven print control was added. |
| SYSTEM-019 | FAIL | **PARTIAL** | Source/build and installer consistency now includes M2 files; live deployment/overlay drift check pending. |
| SYSTEM-020 | FAIL | **FAIL** | No RC8/SWU/IMG package built; explicit stop boundary. |

Additional rows updated: PRINT-009/013/019 and NET-007 reflect the local bridge,
history compatibility and remaining physical/cloud gates; CAM-001..005 reflect
preserved vendor assets and the corrected timelapse export. No blanket PASS was
derived from static mapping or mocks.

## 3. Stock contract trace

Evidence: [vendor-contract-trace.json](../artifacts/phase3m2/vendor-contract-trace.json)
and [research notes](../artifacts/phase3m2/offline-validation.json). Sources are
the preserved official `1.0.6.54.20` rootfs and pinned RC7 Klipper
`v0.14.0`/Moonraker `v0.11.0+985c1d0`.

### 3.1 Vendor UI and backend ownership

The preserved Fluidd-pad UI calls:

* `server.history.list`, `server.history.totals`,
  `server.history.delete_job` for the history store;
* `/settings/cam/?method=get_cam_url` (camera availability),
  `/webcam/` and `/webcam2/` (mjpg streams), `/webcam/input_0.json` and
  `?rotate=` (flip);
* `/time_lapse/time_lapse/` methods `get_config_params`,
  `set_config_params`, `get_slr_camera_config`, `set_slr_camera_config`,
  `get_video_list`, `delete_video`, `download_video`;
* `/control/command?method=get_lida_config`,
  `set_lida_config`, `lida_flow_detect`.

Those camera/SLR/LIDA calls belong to the stock vendor backend/nginx routes,
not Moonraker. The compiled backend (`printer/cxprinter`, `control/models`,
`time_lapse/models`, `plugins/first_laser_detect`) and `capture`/`gphoto2`
remain in the preserved RC7 rootfs; nginx still proxies `/time_lapse`,
`/control`, `/settings` and `/webcam*`. The stock backend also calls
`http://127.0.0.1:<port>/server/history/list_objs`, which RC7 Moonraker lacked.
The preserved stock `mjpg_streamer` upstream launcher is not present in the
base artifacts, so live streaming cannot be certified from these files alone.

### 3.2 Klipper lifecycle/cloud producers

Stock Klipper `extras/tool.py::reportInformation` was not a local UI mechanism:
it spawned an unjoined thread, pinged `api.crealitycloud.com`, then wrote a
single global `/mnt/UDISK/pipe`. The exact stock key producers are:

* `key601` — `PauseResume.cmd_PAUSE` after a successful pause;
* `key602` — `PauseResume.cmd_RESUME` after resume;
* `key603` — `PauseResume.cmd_CANCEL_PRINT` at the end (even idle);
* `key605` — `RunoutHelper._runout_event_handler`;
* `key606` — bed mesh profile save (`points` string);
* `key607` — probe calibration finalize (`z_offset`);
* `key608` — stock VirtualSD completion/error only when `/dev/video0` exists
  (camera/cloud upload request);
* `key701` — stock VirtualSD cancel/completion and key-bearing `gcode` errors,
  emitting an in-memory `cur_print_data` payload;
* `_record_local_log` — reconnect/printer_ready/invoke_shutdown and
  start_print/print_exit_upload_log/local_log_save; it wrote per-slot
  `printerN_stat` and called vendor HTTP log/upload endpoints.

Stock `M600` pauses without emitting `key601`; a standard `PAUSE` emits it.
Stock `reportPrintFileInfo` has no active call site; metadata belongs to the
Moonraker/file-manager path. Stock `key701` terminal values are stale because
the terminal call uses `only_update_status=True`; M2 does not reproduce that
defect.

### 3.3 History and total time

Stock VirtualSD “history” (`record_print_history` /
`update_print_history_info`) is an in-memory cloud payload, not a persistent
history database. Moonraker's `job_history` / `job_totals` is the durable local
history store, and candidate Moonraker already provides crash-interrupted
repair, reconnect/shutdown terminal statuses, metadata and notifications.

Two real compatibility gaps were verified and fixed:

1. Candidate Moonraker dropped `/server/history/list_objs`, while the stock
   `printer/cxprinter` backend calls it. Candidate `/server/history/list`
   also returned the page length in `count`, whereas stock returned the full
   filtered-window count.
2. Stock `PrintStats` wrote `/mnt/UDISK/.crealityprint/printerN_totaltime` as
   cumulative active print minutes. No preserved stock reader uses this file;
   stock Moonraker computes `multi_machine.total_print_time` from
   `/server/history/totals` `total_time/60`. M2 therefore writes a derived,
   atomic per-slot mirror from authoritative Moonraker
   `job_totals.total_print_time` on component init/job finish/total reset; it
   does not revive the Klipper writer as a second owner.

### 3.4 Camera/timelapse/SLR and LIDA

* Moonraker `components/timelapse.py` is byte-identical to stock and all five
  base `timelapse.cfg` copies are present and identical; 58/60 stock preset
  templates include `timelapse.cfg` (V3 SE/KE omit it). The component exposes
  `/machine/timelapse/render`, `/saveframes`, `/settings` and
  `/lastframeinfo`, but stock UI settings write vendor `time_lapse.yaml` and
  the vendor pipeline, not Moonraker's DB config; these are separate
  contracts and were not conflated.
* The stock `saveFramesZip()` has an inherited `NameError` (`filename_extend`
  is undefined; it is only assigned in `render()`). M2 patches this method
  through the compatibility loader and tests synthetic ZIP export, empty
  frames, already-running and error cleanup.
* Stock VirtualSD per-layer capture/SLR code injects retract/lift/park motion
  at hardcoded `X5 Y150`, uses blocking sleeps/subprocesses in the reactor
  thread and unjoined gphoto/capture threads, ignores return codes, and can
  run SLR motion independently of the USB timelapse toggle. It is not ported.
* Stock LIDA waits for `/tmp/scan_*.temp` markers, can re-run `G28`, and can
  issue `PAUSE` when `is_error_pause` is true. The preserved backend references
  missing `plugins.ai_app_laser`, `plugins.ai_test_flow_detect`,
  `plugins.laser_xy_cal` and `plugins.orbbec`; `/dev/ttyLaser` and AI
  services (`127.0.0.1:7126-7128`, `/tmp/ai_server_uds`) are not available.
  LIDA status is therefore explicit `unavailable`/`blocked`, with
  `auto_pause_enabled=false` and no motion/flow/print-state changes.

## 4. Implementation

### 4.1 New/changed Klipper compatibility

`revival/tools/phase3m2_klipper_compat.py` (installed in
`usr/lib/sonicpad/klipper_compat`, loaded after Phase 3M.1):

* local-only event bridge for start/pause/resume/cancel/complete/error,
  recovery abort, runout, probe-calibrate and bed-mesh-save; pause edges are
  edge-triggered, M600 has no `key601`, resume has `key602`, terminal summary
  has `key701` and is emitted once per active print;
* hooks for real pinned Klipper classes (`PrintStats`, `RunoutHelper`,
  `ProbeCommandHelper`, `ProfileManager`, `GCodeDispatch`), with failures
  isolated from print behavior;
* `extras.tool` import alias to `phase3m2_tool`;
* per-slot `klipper-m2-slotN.json` status with explicit hardware/AI/cloud
  capability and local-only flags.

`revival/tools/phase3m2_tool.py` provides bounded per-slot JSONL spooling under
`sonicpad/state/print-events-slotN.jsonl`, stock-format
`compress_key701`, a bounded pure-Python G-code header metadata reader, and
the mock-only transport hook. It imports no network/socket/subprocess module
and never writes `/mnt/UDISK/pipe` or `printerN_stat`.

`revival/tools/phase3m_klipper_compat.py` (Phase 3M.1) now:

* hashes the recursive `[include]` configuration closure and records
  `closure_sha256` in checkpoint identity, rejecting included macro/homing/mesh
  changes, missing/recursive includes and conflicting kinematics/MCU values;
* invokes optional Phase 3M.2 local lifecycle hooks without changing recovery
  behavior or safety gates.

### 4.2 New/changed Moonraker compatibility

`revival/tools/phase3m2_moonraker_compat.py` (installed in
`usr/lib/sonicpad/moonraker_compat`, loaded by
`phase3k_moonraker_sitecustomize.py`):

* restores `/server/history/list_objs` and stock full-window `count` for the
  history list endpoints via an import hook; no history row is written or
  synthesized;
* writes the derived per-slot `printerN_totaltime` mirror atomically after
  component init, job finish and totals reset;
* fixes `Timelapse.saveFramesZip()` with normalized frame/output paths,
  ZIP cleanup in `finally`, explicit skip/running/error results and bounded
  error handling.

Installers updated: `phase3m_compat_hotfix.py` copies M2 Klipper files and
verifies them; `phase3k_multiprinter_hotfix.py` copies/stages/verifies M2
Moonraker file; both sitecustomize loaders import M2 after existing Phase 3M.1
or Phase 3K hooks. `phase3h_rc7_boot.install` already calls both installers
before `overlay.write_manifest`; the overlay `MANAGED` ledger is unchanged
(new files live in the new release tree). No RC8 artifact was built.

### 4.3 Cloud/local separation

The local diagnostic spool is the default and only production sink. The
`transport` hook exists solely for mock/recorded tests and future owner-approved
work; no TCP/HTTP/DNS/pipe code or Creality credentials were added. External
cloud reporting/enablement remains an explicit owner privacy decision.

## 5. Validation and evidence

Final offline runs:

* **240 tools tests OK** (`skipped=1`, 47.619 s)
* **24 routing-proxy tests OK** (3.990 s)
* **19 new Phase 3M.2 tests OK** (1.316 s)
* real pinned Klipper catalog loader **49/49 OK** (20.022 s)

Classification:

* **Real pinned components/fixtures:** Klipper `GCodeMove`/`PauseResume`/
  `VirtualSD`/`PrintStats` through the Phase 3M.1 harness; recursive include
  closure parser against pinned config semantics; SQLite `job_history` schema
  fixture; stock compiled backend/capture/gphoto/nginx asset hashes; stock
  Fluidd-pad endpoint literals; Moonraker timelapse hash identity.
* **Controlled mocks/fixtures:** toolhead/heater/MCU/reactor effects;
  Moonraker History/Timelapse wrapper classes; fake `/dev` capability nodes;
  in-process mock event transport; synthetic frames and print profiles.
* **Static only:** vendor compiled backend routes/assets; stock UI endpoint
  contract; Moonraker component byte-identity.
* **Not tested:** physical motion/heating/pause/resume/M600/runout/power loss,
  real camera stream or SLR/gphoto capture, real LIDA hardware/AI, real
  Moonraker process render (host lacks ARM64 dependency environment), real
  cloud/vendor HTTP/account, live deployment or RC8 packaging.

Logs and machine-readable results: [artifacts/phase3m2](../artifacts/phase3m2/).
See `offline-validation.json`, `vendor-contract-trace.json`,
`integration-paths.json`, `source-hashes.json`, and the four test logs.

## 6. Remaining gates and research backlog

**Physical/owner gates (unchanged or new):**

1. Camera enumeration, live stream/flip, multi-camera reconnect and
   resolution/focus require real camera hardware and the vendor camera
   userland; no hardware was contacted.
2. Standard Moonraker timelapse capture/render requires a camera and physical
   test; stock per-layer capture/SLR motion is blocked pending separate motion
   safety and SLR hardware qualification (or explicit scope exemption).
3. LIDA first-layer/flow requires the missing AI/laser plugin stack,
   `/dev/ttyLaser`, AI service contract and a safety/privacy qualification for
   any automatic pause/G28/flow behavior. Keep disabled until then.
4. External cloud telemetry/reporting requires owner privacy/account approval
   and a separately qualified opt-in transport; local-only remains default.
5. Physical power-loss recovery remains disabled by default; model policy
   qualification and supervised acceptance remain required.
6. Multi-slot live trials, live history/normal print, F103 64 KiB hardware and
   the remaining printer/UI/thermal/motion/camera physical gates remain for
   Phase 3N.

**V3 SE/KE and small-flash research backlog (no scope change):**

* Ender-3 V3 SE (`bg-20`) and V3 KE depend on stock-only `prtouch_v2.py` and
  `z_compensate.py`; remain unsupported. A future port needs pinned upstream
  or board-specific driver sources, probe/bed validation and physical
  qualification; no speculative port in M2.
* Canonical ARM64 coverage remains 36/38 for the Phase 2C profile set plus
  HC32F460: only STM32F042 (5,202 B) and SAMD21E15 (7,174 B) fail
  full-featured capacity. Four small AVR profiles build under canonical ARM64
  but lack verified board/wiring profiles and remain not physically flash
  eligible. Phase 3F limited-code-size candidates remain disabled. No
  unsupported board or laser was enabled.

## 7. Stop state

Phase 3M.2 is an offline local-parity milestone. The branch is committed and
pushed for owner review. No live deployment, device/camera/AI/cloud contact,
physical operation, MCU flash, rootfs OS/bootloader replacement or RC8/SWU/IMG
packaging occurred. Owner review is required before Phase 3N physical
acceptance or any RC8 packaging decision.
