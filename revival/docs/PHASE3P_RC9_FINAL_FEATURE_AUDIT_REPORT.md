# Phase 3P — RC9 final feature audit, owner-regression investigation and remediation plan

**Audit date:** 2026-12-31 UTC to 2027-01-01 UTC
**Baseline:** `f1519e1a7787d7fd06bab65ec4903a4d7e8b2388` on `phase2d/native-builder-corrections`
**Audited device:** authorized Sonic Pad at the host workspace target (identity redacted in published evidence)
**Scope:** audit only. No firmware build, fix, install, flash, service restart, reboot, factory reset, G-code,
heating, motion, print start/resume/cancel, API POST, cloud contact, user-data write or public release was performed.

## 1. Verdict

**RC9 `1.0.6.54.29-rc9` is NOT accepted as a stable runtime release. The live device has the
RC9 rootfs installed, but the effective runtime is RC8 after a failed boot-time RC9 trial.**

The owner's report that RC9 was installed successfully via USB is supported by the live
rootfs, slot and firmware environment. The owner's report that a real print completed is also
supported by live history: job 000008 ran `2026-12-31T15:28:47Z` to `17:37:28Z` and completed.
**That print and the later interrupted print both ran on the RC8 fallback runtime**, not on RC9.
The effective runtime must not be inferred from the rootfs marker or the backend-reported
`V1.0.6.54.29` string.

The RC9 health trial recorded `trial_healthy_samples=0` and rolled back at
`2026-12-31T12:18:30Z`; the rejection marker records `fallback: rc8`. The runtime pointers are
`current=releases/rc8`, `previous=releases/rc7`; the rejection record prevents the same RC9
manifest from being retried automatically on later boots. The live service processes resolve
their executable to `releases/rc8/python/bin/python3.12`.

Three additional findings block the owner's core workflows:

| Finding | Matrix row(s) | Status | Root cause established |
|---|---|---|---|
| OrcaSlicer Wi-Fi upload does not auto-start | PRINT-002, PRINT-020, FILES-008 | Confirmed wrong-slot/default-port path; exact client action needs owner confirmation | Port-80 `/api|/server` routes to slot 1 (unconfigured) while slot 2 is configured; shared gcodes root makes the upload visible; start fails on slot 1 and Moonraker returns upload 201 with `print_started=false`. |
| Sprite Extruder selection does not persist | UI-012, CAL-006, CAL-007 | Confirmed static contract gap | Original UI sends a stale `rotationDistanceValue` in `set_press_advance`, then calls stock Klipper websocket methods `printer.set_extruder_rotation_distance`/`printer.set_extruder_gear_ratio`; stock Klipper registers those endpoints, RC9 Klipper does not. |
| OrcaSlicer inserted pause cannot be resumed from touchscreen | PRINT-021, PRINT-003 | Confirmed for inserted `M25` pause | The G-code contains `M25` (not PAUSE/M600/M0). `M25` pauses `virtual_sdcard` but leaves `pause_resume.is_paused=false`; touchscreen Resume reaches standard Moonraker resume → Klipper `RESUME`, which aborts with “Print is not paused, resume aborted”. Real-module lab confirms; M24 resumes. |

The current printer is not idle: the CH341 USB MCU adapter disconnected at kernel uptime
24003.2 s (~`2026-12-31T18:54:03Z`), Klipper entered shutdown at `18:54:27Z`, and job 000009
has remained `paused`/`klippy_shutdown` at 37.83% with no MCU for more than 11 hours. Heaters
are at target 0. This is a real MCU-link failure, not expected offline and not power-loss
auto-recovery. A 15-minute read-only stability window showed no new service/restart or
Klipper-communication event, but the device remained unhealthy and the job remained paused.

**Stable-release blockers vs documented optional scope**

Blocking: RC9 runtime activation/identity (SYSTEM-021/006/022); the three owner workflows
(PRINT-020/002, UI-012, PRINT-021); and the current physical MCU link/paused-job disposition
— the last is an owner hardware/recovery gate. The existing RC9 packages are a valid audited
base for a **new candidate**, not a stable release.

Optional/unsupported or explicitly disabled: CAM-006/007/008 AI/cloud/SLR/LIDA, V3 SE/KE
`prtouch_v2` support, laser, external cloud reporting, automatic power-loss recovery,
M600/SWAP_RESUME physical material-break acceptance (pending rather than failed), and
factory-reset/PhoenixSuit/FEL physical recovery. These must remain explicit in release notes
and must not be counted as working because UI routes or assets exist.

## 2. Live read-only audit

### 2.1 Identity, slots and integrity

| Item | Observation |
|---|---|
| Kernel root | `/dev/mmcblk0p8` (slot B) |
| Rootfs/ROM release | `1.0.6.54.29-rc9`; base `1.0.6.54.20` |
| bootenv | `boot_partition=bootB`, `root_partition=rootfsB`, `systemAB_next=B`, `swu_version=1.0.6.54.29` |
| Runtime pointers | `current=releases/rc8`, `previous=releases/rc7` |
| `runtime-ready` | `release=releases/rc8`, `seed_version=rc9`, time `2026-12-31T12:18:30Z` |
| Rejection marker | RC9, fallback `rc8`, reason `runtime trial rolled back`, `rejected_utc=2026-12-31T12:18:30Z`, manifest `9ebc4376…f3b5a` |
| Other markers | `.phase3-trial`, `.phase3-pending`, `.phase3-restart-pending` absent |
| Overlay manifest | Merged = upper = ROM = `f70109edbc45ad853310000d269c618e6578b6629eb39af8132da5a722763668` (matches the RC9 artifact) |
| Overlay ledger | `applied`, `changed=5`, `trusted_lower=true`, lower release RC9 |
| Managed files/helpers | 18/18 desired SHA-256 values match; `phase3k_multiprinter.py` and `moonraker_compat/sitecustomize.py` match the RC9 manifest |
| Slot superblocks | `mmcblk0p7` older (content not independently verified), `mmcblk0p8` active RC9 rootfs; raw slot A contents were not independently hash-verified |
| Backend-reported version | `machine_version=V1.0.6.54.29` (misleading for effective runtime) |
| Process identity | Klipper/Moonraker/builder/proxy `/proc/<pid>/exe` resolves to `releases/rc8/python/bin/python3.12` |

The overlay and managed helpers are genuinely RC9 and pass their hash checks. The shared
overlay does not make the runtime RC9. The full SWU wrote the inactive slot B and switched
boot; raw slot A was retained by that policy but was not mounted or independently verified
in this read-only audit. The overlay is shared by A/B, so it is not a per-slot rollback
island.

### 2.2 Why the RC9 trial failed (high-confidence root cause)

This was not an MCU failure at install time: the rollback snapshot shows slot-2 Klipper
`ready` and `safe_to_restart=true`, and the rollback restart completed all actions with
`rc=0`.

Evidence:

* Boot epoch from `/proc/stat` btime is `2026-12-31T12:14:18Z`.
* Process `/proc/<pid>/stat` start times place nginx at 6.22 s, Qt browser at 7.36 s,
  `klipper_mcu` at 10.92 s, the health supervisor at 11.71 s and the vendor backend at
  12.88 s after boot.
* The boot log publishes `runtime-ready` for RC9 at `2026-12-31T12:17:30Z`, about 192 s
  after boot. The trial was activated at about `12:15:30Z` (~72 s after boot), inferred from
  the default 180 s timeout and rollback at ~252 s.
* Every Klipper, Moonraker, builder, proxy and health init script has a `runtime-ready`
  gate. The services therefore ran before the boot script published the marker, indicating a
  stale marker/ordering race (the previous boot's marker was still present while the boot
  preparation was in progress). They were started from the pre-switch `current=rc8`.
* `health_supervisor.py` `process_uses_release()` requires processes to have started at or
  after the trial's `not_before_uptime`. The early services could not count as fresh
  active-release processes. The trial never reached eligible healthy samples:
  `trial_healthy_samples=0`. At the timeout the trial was ineligible and rolled back.

The Phase 3O chroot rehearsal called the runtime init directly without real procd service
ordering, so it did not exercise this race. This explains why 4/4 runtime rehearsal cases
passed while the physical cold boot fell back.

**Minimal correction direction (not applied):** make boot service gating use a marker tied
to the current boot/current release (or remove/invalidate the stale marker before any
service can read it), ensure the release is activated before long-running services start,
and add a real cold-boot test that requires `current/rc9`, active processes from rc9, a
committed trial, and no rejection marker. Do not shorten/disable the trial or force health.

### 2.3 Services, compatibility, UI and counts

* All four Moonraker ports returned HTTP 200 for `server/info`. Slot 1/3/4 are unconfigured
  and report `klippy_state=disconnected`; slot 2 (configured Ender-3 S1 Plus) reports
  `klippy_state=shutdown` / `Lost communication with MCU 'mcu'`.
* Slot-2 Klipper is `v0.14.0+c9559fa`; Moonraker is `v0.11.0+985c1d0`. Compatibility status
  is `ok=true` (PID 5284; M600/SWAP_RESUME registered; gcode_move/pause_resume/
  virtual_sdcard patches loaded). Health compatibility is exempt for fallback
  (`active rc8 differs from rootfs runtime rc9`).
* Health: `current=rc8`, `healthy=false`, `trial_result=rolled_back`,
  `infrastructure_ok=false`, `restart_pending=false`, failure streak increasing,
  `unexpected_klipper_errors=[2]`. This correctly reports a real failure, not expected
  offline. Freshness is 1 for builder, both configured Klipper/Moonraker slots, all other
  Moonraker instances and proxy.
* Builder `/health` 200 `ok` source commit `c9559fa…`; routing proxy
  `/__sonicpad_health` 200 `ok`, `ota_isolation=true`, `bootguide_guard=true`.
* UI `GET /` 200; `/machine/multi_machine` 200; vendor
  `/settings/machine_info/?method=get_machine_info` 200 code `0000`; multimachine endpoint
  200 with one slot-2 printer entry and `status_reason` “USB serial link is absent:
  /dev/serial/by-id/usb_serial_2”.
* History/API counts: slots 1-4 `5/9/0/0` rows. The slot-2 count increased through new jobs;
  this is normal history growth, not corruption. Slot-2 `printer.cfg` matches its latest
  backup (`c36f945e…`), 10 G-code files remain.
* Storage headroom at audit: about 4.27 GB free on UDISK and 257 MB free on overlay.
* OTA isolation policy is present and enabled; blocked online upgrade/install methods are
  enumerated; the upgrade host is mapped to `0.0.0.0`; no cloud or upgrade POST was made.
* Security posture: nginx serves HTTP on port 80 and LAN-visible auxiliary HTTP/API ports;
  all four Moonraker ports bind `0.0.0.0`; dropbear SSH, adbd and the vendor Django backend
  are listening; no active nginx TLS listener/certificate was found (TLS examples are
  commented out). Moonraker has a CA-bundle environment for outbound verification, not a
  UI server TLS configuration. Legacy kernel 4.9.191, QtWebEngine 5.12.9 and vendor
  Python 3.7 remain. This is an exposure review, not an exploit test; no configuration was
  changed.

### 2.4 Print history, MCU disconnect and stability window

| Time (UTC) | Event |
|---|---|
| 2026-12-31 12:14:18 | Boot with RC9 rootfs on slot B; services start 6-13 s later |
| 2026-12-31 12:15:30 (derived) | RC9 runtime trial activates; early processes predate it |
| 2026-12-31 12:17:30 | `runtime-ready` published for RC9; services already running |
| 2026-12-31 12:18:30 | Trial rollback to RC8 (`trial_healthy_samples=0`); rejection marker fallback RC8 |
| 2026-12-31 12:21:54 | Slot-2 job 000007 starts on RC8 fallback; manual pause 12:28:23, resume 12:29:20, cancel 12:32:25 |
| 2026-12-31 14:37:42 / 14:39:22 / 14:44:12 | Three OrcaSlicer `/api/files/local` uploads via port 80 return 201; no start logged |
| 2026-12-31 15:28:47 | Job 000008 (OrcaSlicer metadata) starts on slot 2; completes 17:37:28 (7439 s print) |
| 2026-12-31 18:12:42 / 18:12:46 | OrcaSlicer upload; then slot-2 job 000009 starts (caller not proven) |
| At offset 444804 | Private G-code reaches `;PAUSE_PRINT` / `M25`; print_stats pauses at 444.24 s print duration |
| ~2026-12-31 18:54:03 | CH341 USB MCU disconnect at kernel uptime 24003.2 s |
| 2026-12-31 18:54:27 | Klipper shutdown; job 000009 history status `klippy_shutdown` |
| 2027-01-01 05:18-05:34 | 15-minute read-only monitor (31 samples/905.95 s): ports/UI/history stable, no new restart/communication event, but health false and job paused |

The completed print is recorded as **owner-reported and live-observed on the RC8 fallback
runtime**, not as an RC9 runtime acceptance. The launch method of job 000008 was not
attributable from server logs (the touchscreen and remote paths are both plausible); it
must not be used to infer that Wi-Fi upload auto-start or RC9 pause/resume worked.

The earlier RC8 slot-2 restart transient did not recur in this 15-minute window. Its root
cause remains unresolved and is not claimed fixed. The current health failure is explained
by the physical MCU disconnect, not by that earlier restart.

### 2.5 Read-only limits and skipped scope

* No POST, service restart, reboot, reconnect, reset, flash, upload, print, G-code, heating,
  motion or config write was performed. Raw device logs/session data remain outside Git.
* No raw slot-A mount/hash check; no factory reset, clean stock-to-RC9 or PhoenixSuit/FEL
  validation; no physical MCU/heater/endstop/runout/camera/material-swap test.
* The live runtime is RC8 fallback; live observations are identity/config-preservation and
  failure evidence, not RC9-runtime acceptance.
* Stock Cython modules (123 in the inventory) are opaque. Module names and symbol strings
  were inspected; no source recovery or exhaustive per-method behavioral proof was claimed.
  The three regression conclusions are based on original source/UI/API traces and an
  isolated real-module lab, not on guessed Cython internals.
* Exact OrcaSlicer host type/address/port/action and exact touchscreen tap time are not in
  server logs. Owner confirmation is required for those two details.

## 3. Owner-reported regressions

### 3.1 Wi-Fi upload does not auto-start (PRINT-002 / PRINT-020 / FILES-008)

**Status:** a concrete wrong-slot/default-port wiring failure is confirmed; the owner's exact
OrcaSlicer host/port/action remains to be confirmed.

The configured printer is slot 2 on Moonraker 7126. OrcaSlicer HTTP traffic appears in the
port-80 nginx log, and stock/RC9 port-80 `/api` and `/server` locations proxy to
`upstream apiserver = 127.0.0.1:7125` — slot 1, which is unconfigured. All four Moonraker
instances share `/mnt/UDISK/.crealityprint/upload` as the `gcodes` root. An upload through
slot 1 therefore succeeds and appears in slot 2's list, while `start_print` runs against
slot 1's disconnected Klipper. The upstream Moonraker upload handler catches that start
error and returns a successful upload (201) with `print_started=false`; `queue_gcode_uploads`
is false. The owner sees a file and no print.

Live correlation:

* Three OrcaSlicer uploads on 2026-12-31 at 14:37:42Z, 14:39:22Z and 14:44:12Z returned
  201; no start is logged for them. A local UI/touchscreen-originated start followed at
  15:28:47Z (start caller not conclusively proven) and that job completed.
* A later 18:12:42Z upload was followed by a slot-2 start at 18:12:46Z. The caller is not
  proven; this does not establish OrcaSlicer auto-start for the failing attempts.
* Stock nginx has the same port-80-to-slot-1 mapping. This is a configuration/design
  mismatch exposed by the multi-instance shared root, not an RC9-added nginx route. The
  exact client configuration that worked before must be confirmed.

**Minimal correction:** route/configure the selected printer slot for the client's host/port;
return `print_started`, `print_queued`, effective slot and start errors to the client
instead of an indistinguishable 201; isolate per-slot file attribution; add tests for
upload-only (must not start), upload+print on the selected slot, wrong-slot rejection,
busy/paused refusal and start-failure propagation. Keep busy guards.

### 3.2 Sprite Extruder selection does not persist (UI-012 / CAL-006 / CAL-007)

**Status:** confirmed static stock/RC9 contract gap; no live UI save or config change was
performed.

The original Fluidd-Pad `extrusion-config-page` has options `diy`, `sprite` (“Sprite
Extruder”) and `mk8`. Selecting `sprite` changes local `rotation_distance=7.5` and
`gear_ratio 1:1`, but the save POST to `/settings/machine_info/` (`method=set_press_advance`)
sends `this.rotationDistanceValue` — the old value from `get_press_advance`, not the
selected value. After the POST, the UI calls
`printer.set_extruder_rotation_distance` and `printer.set_extruder_gear_ratio` and then
`SAVE_CONFIG`.

Stock Klipper `pause_resume.py` registers `extruder_rotation_distance`,
`extruder_gear_ratio`, `set_extruder_rotation_distance` and
`set_extruder_gear_ratio`; its handlers run `SET_ROTATION_DISTANCE`/`SET_GEAR_RATIO` and
restart Klipper. The pinned RC9 Klipper `pause_resume.py` registers only
`pause_resume/pause|resume|cancel`; no `SET_ROTATION_DISTANCE`/`SET_GEAR_RATIO` strings
were found, and no compatibility shim in the audited RC9 source/overlay references the
stock endpoint names. The effective calls therefore have no handler on RC9, and even a
successful backend path would receive the stale value.

**Minimal correction:** restore compatible stock endpoints or map the original UI methods
to supported Klipper configuration operations; send the selected rotation distance; persist
and read back `rotation_distance`/`gear_ratio` per selected slot; test DIY/Sprite/MK8,
per-slot isolation, SAVE_CONFIG and reopen/reboot readback. Do not alter live extruder,
calibration, `printer.cfg`, heating or motion.

### 3.3 OrcaSlicer inserted pause cannot be resumed from the touchscreen (PRINT-021 / PRINT-003)

**Status:** confirmed root cause for the inserted pause path; the later MCU disconnect is a
separate independent failure.

The private G-code around the live file position 444804 has only:

```text
;PAUSE_PRINT
M25
```

No `PAUSE`, `M600` or `M0` command was present. `M25` in Klipper `virtual_sdcard.py` calls
only `do_pause()`; it does not set `pause_resume.is_paused`, `sd_paused` or a saved
`PAUSE_STATE`. The original touchscreen Resume handler calls `printerPrintResume()` →
`printer.print.resume` websocket action; via the RC9 proxy/Moonraker this reaches standard
Moonraker resume, which asks Klipper to execute `RESUME`. Klipper's `cmd_RESUME` aborts
when `is_paused` is false:

```text
Print is not paused, resume aborted
```

Moonraker still returns an apparently successful HTTP 200 response. The isolated
real-module lab (pinned RC9 Klipper/Moonraker + stock host-MCU simulator) reproduced this:
after M25 the job is `paused` with `pause_resume.is_paused=false`; standard resume returns
200 but stays paused and Klipper logs the abort; `M24` resumes directly and completes the
file. Standard manual PAUSE/RESUME worked in the earlier job 000007; this is specific to
the M25 inserted pause path.

The job was later independently affected by the MCU disconnect at ~18:54:03Z. If the
owner's Resume tap occurred after that time, the shutdown alone prevents resume; if it
occurred while the job was still controller-paused, the M25 state mismatch is the confirmed
software cause. The exact tap time is not in the server logs.

**Minimal correction:** integrate M25 with `pause_resume` state/position/G-code-state
retention (or safely map a verified `virtual_sdcard` pause to M24-style continuation),
propagate abort/errors to the UI, and preserve standard PAUSE, M600/SWAP_RESUME, runout,
cancel and repeat-resume behavior. Never force continuation, bypass thermal/interlock
checks or enable automatic power-loss recovery. Add M25/M24/M600/PAUSE/custom-macro/cancel
tests. A supervised real print is a separate owner gate.

## 4. Systematic end-to-end feature wiring audit

The machine-readable graph is [wiring-graph.json](../artifacts/phase3p/wiring/wiring-graph.json),
with [coverage-ledger.csv](../artifacts/phase3p/wiring/coverage-ledger.csv) and
[coverage-summary.json](../artifacts/phase3p/wiring/coverage-summary.json). It starts from
the preserved Phase 3L crosswalk (130 stock routes, 142 API method literals, 119 endpoint
path literals, 42 init scripts, 123 Cython module names and 7 QML method literals) and
appends explicit traced/verified/broken edges. The 130/142/119/42/123/7 counts are inventory
counts, **not** exhaustive behavioral coverage.

### Generated coverage

| Measure | Count |
|---|---:|
| Graph nodes | 722 |
| Graph edges | 2,367 |
| Static inventory mapping edges (unverified) | 2,333 |
| Explicit finding edges | 34 |
| Verified live | 14 |
| Verified offline | 2 |
| Broken confirmed | 11 |
| Unresolved | 3 |
| Gated/disabled/known-boundary | 4 |

The 2,333 mapping edges cover the 663 crosswalk inventory items (some items map to multiple
matrix rows). They remain `mapped_static`: a route/method/module name existing in stock or
being preserved in RC9 does not prove that a UI action reaches a handler, that a handler
returns the right contract, or that a consumer persists/readbacks the result. The explicit
edges carry the actual Phase 3P evidence. The three regression findings contribute most of
the confirmed broken edges:

* boot ordering/stale `runtime-ready` and trial eligibility;
* rootfs/version identity versus effective runtime;
* port-80 slot-1 routing, shared upload root and swallowed start error;
* original Sprite UI's stale POST payload and missing RC9 Klipper endpoints;
* `M25`/`RESUME` state mismatch and misleading HTTP 200.

### Flagged wiring and contract issues

* **Dangling original-UI handlers:** the extrusion-config page calls stock Klipper webhooks
  that are absent from RC9's pinned Klipper; no compatibility shim was found.
* **False-success responses:** Moonraker upload catches start errors and returns 201 with
  `print_started=false`; standard Moonraker resume returns 200 while Klipper aborts RESUME.
  A UI that only checks HTTP/code can show success while nothing happened.
* **Shared-state/wrong-slot leakage:** all four instances share the gcodes root; uploads are
  visible across slots, and the default port-80 API upstream is slot 1. Status/history
  retrieval is per-instance, but file ownership/attribution is not.
* **Unconditional UI console labels:** the original touchscreen adds console text `M600` /
  `SWAP_RESUME` around pause/resume; the actual action is `printer.print.pause/resume` plus
  `PAUSE`/standard resume. This labels can mislead diagnosis and should not be used as
  proof of which macro ran.
* **M25 pause event gap:** `print-events-slot2.jsonl` recorded standard pause/resume/cancel
  for job 000007 but no `print_pause` event for the M25 pause of job 000009. M25 bypasses
  the pause_resume state hooks, so local lifecycle event completeness is also affected.
* **Opaque Cython/tool limits:** 123 Cython modules are inventoried as opaque binaries;
  only module/symbol strings and observed endpoints were inspected. No claim of full
  source or full behavioral coverage is made.
* **Security/exposure:** LAN HTTP API/SSH/adbd listeners and no active nginx TLS; legacy OS
  and embedded Qt/Python. This is a documented risk, not a proven exploit; no testing or
  change was performed.

A feature-by-feature reconciliation is in
[feature-parity-matrix.csv](../artifacts/phase3p/feature-parity-matrix.csv) (120 rows:
113 historical IDs preserved plus 7 new granular rows). See section 5.

## 5. Parity reconciliation

The preserved 113-row matrix had historical totals: 11 PASS, 82 PARTIAL, 3 FAIL, 14
UNTESTED, 1 UNSUPPORTED, 1 INTENTIONALLY_DISABLED and 1 N/A. Those are historical
statuses, not current live scores. Phase 3P preserves the original 18 columns verbatim and
appends `rc9_status`, `rc9_evidence_type`, `priority`, `reproducible_test` and `rc9_notes`.

**New RC9 assessment (120 rows):**

| RC9 status | Count |
|---|---:|
| PASS | 8 |
| PARTIAL | 85 |
| FAIL | 11 |
| UNTESTED | 12 |
| N/A | 2 |
| UNSUPPORTED | 1 |
| INTENTIONALLY_DISABLED | 1 |

**Evidence type:** live read-only 28, offline 37, static 36, untested 19.
**Priority:** P0 5, P1 29, P2 83, P3 3. Historical P0 rows (safety and recovery) were
retained; new P0 rows are SYSTEM-006 and SYSTEM-021. Owner-report evidence is recorded in
the matrix and report, but most owner-observed claims also have a live read-only or
offline/static basis and are labeled conservatively.

Rows with a historical `LIVE_API` pass that was not revalidated on the current device were
downgraded to UNTESTED or PARTIAL (for example SETUP-004 and MULTI-005), and SYSTEM-019 is
N/A as a historical RC7 row. Offline PASS rows remain offline PASS for the packaged
RC9/base logic; they are not live RC9-runtime passes. The live runtime is RC8 fallback.

**New granular rows:**

* SYSTEM-021 — RC9 cold-boot runtime activation/trial commit (FAIL, P0).
* SYSTEM-022 — Rootfs/UI version identity versus effective runtime identity (FAIL, P1).
* PRINT-020 — OrcaSlicer Wi-Fi upload-and-print auto-start/slot selection (FAIL, P1).
* UI-012 — original UI extruder model selector persistence (FAIL, P1, static).
* PRINT-021 — OrcaSlicer-inserted M25 pause + touchscreen Resume (FAIL, P1).
* FILES-008 — four-instance upload routing/per-slot attribution (FAIL, P1).
* PRINT-022 — paused-job disposition/recovery after MCU USB disconnect (PARTIAL, P1).

**Known boundaries retained:** CAM-006/007/008 remain FAIL; external cloud reporting is
intentionally disabled; power-loss recovery remains shipped disabled; M600/SWAP_RESUME
physical material-break acceptance remains pending; V3 SE/KE and laser remain
UNSUPPORTED/disabled; factory reset, clean stock-to-RC9 and PhoenixSuit/FEL remain
unproven physical gates. Stock omissions are distinguished from RC9 regressions in the
row notes.

The matrix summary is [parity-summary.json](../artifacts/phase3p/parity-summary.json).

## 6. Prioritized remediation and acceptance plan

The full ranked list with impact, evidence, minimal correction, dependency and gate is
[prioritized-gaps.csv](../artifacts/phase3p/prioritized-gaps.csv). This is documentation
only; no fix was applied.

### P0 — release identity and runtime activation

1. **SYSTEM-021 / SYSTEM-006:** fix the boot ordering/stale `runtime-ready` race so the
   selected release is active and services start from it before the health trial begins;
   add a real cold-boot A/B acceptance test requiring active processes from RC9, a committed
   trial and no rejection marker. Keep the 180 s trial and safety gates; do not force a
   commit.
2. **SYSTEM-022:** surface the effective runtime version and rejection state in the UI and
   health/status APIs so rootfs/UI labels cannot be mistaken for runtime identity. Add an
   identity contract test.

### P1 — owner workflows and physical state

1. **PRINT-020/002 / FILES-008:** confirm OrcaSlicer host/type/address/port and failing
   action; route or configure the selected slot; make `print_started`/errors/effective slot
   explicit; isolate per-slot attribution; test upload-only vs upload+print and wrong-slot
   guards. Do not make upload-only start a print.
2. **UI-012:** restore compatible extruder-model persistence; fix the stale POST value;
   test DIY/Sprite/MK8, per-slot isolation, SAVE_CONFIG and reboot readback. No live
   extruder/calibration change.
3. **PRINT-021 / PRINT-003:** integrate M25 with pause_resume state/position restoration or
   safely map verified virtual_sdcard-paused jobs to M24 continuation; return errors to the
   UI; preserve standard PAUSE/M600/cancel and safety checks; test with real modules.
4. **PRINT-015/022:** owner must inspect/reconnect the USB MCU device and decide explicit
   recovery/cancel for the paused job. The printer is currently unsafe to treat as idle or
   ready; do not auto-resume after MCU/power loss. Add safe disposition messaging and a
   supervised recovery test.
5. **SYSTEM-011/008/013/014:** after the runtime fix, perform the separate owner-approved
   cold reboot, fallback, factory-reset and clean recovery acceptance with verified
   backups. The current install evidence confirms rootfs only; it does not confirm RC9
   runtime or recovery.

### P2 — secondary functionality, security and pending acceptance

* **PRINT-006/010/017:** supervised physical runout/material-swap/exactly-once
  M600/SWAP_RESUME test; keep cloud reporting disabled.
* **CAM-006/007/008, SAFETY-005, CAL-009:** keep documented failures/disabled/unsupported
  scope; require vendor/hardware evidence and separate cloud/safety approval to change.
* **Security:** document LAN-only trust boundary and legacy stack; consider TLS,
  authentication and disabling unused services in a separately approved hardening change.
* **SYSTEM-007/015/017:** test backup/export/import/restore in a disposable fixture or
  after verified backup; factory reset stays a separate destructive gate.

### P3 — documentation/acceptance hygiene

Keep historical reports unchanged; use the new RC9 acceptance checklist and matrix; update
owner confirmations and release notes when a new build/acceptance happens.

### Owner-assisted safe test sequence (after a separately approved fix/build)

1. **Preserve:** idle the machine, back up printer/user data, record exact hashes of the
   candidate, and prepare a verified recovery path. Do not reset or flash during this audit.
2. **Physical link:** with power-off/cable inspection, reconnect/inspect the USB MCU path;
   verify the expected serial link and Klipper ready. Decide explicitly whether to cancel
   the stuck job; do not resume it automatically. A supervised new print is safer than
   forcing continuation of a job paused for many hours.
3. **Cold boot / identity:** install/activate the new candidate only under separate owner
   approval; cold boot; require active rootfs and runtime rc9, trial committed, no
   rejection marker, all four ports 200, Klipper/MCU ready, UI/backend 200, overlay/helper
   hashes verified, and history/config calibrated.
4. **Stability:** run a 15-minute read-only monitor and confirm no new process restart,
   Klipper communication loss or unexpected health error; check storage and temperatures.
5. **Owner workflows:** on the idle printer, test (a) OrcaSlicer upload-only and
   upload+print to the selected slot, including a wrong-slot refusal check; (b) DIY/Sprite/
   MK8 selection through the documented screen with readback after reopen/reboot;
   (c) a supervised test print with an inserted M25 pause, touchscreen resume and cancel,
   then standard PAUSE/RESUME and M600/SWAP_RESUME only when material/safety setup is ready;
   (d) Generate/Export and non-destructive UI/network/language/sleep/keyboard checks.
6. **Destructive gates:** factory reset, minimal SWU, clean stock-to-RC9 and
   PhoenixSuit/FEL remain separate explicitly approved tests after verified backups and
   recovery rehearsal.

## 7. Evidence, limitations and stop boundary

Primary evidence:

* [live-audit.json](../artifacts/phase3p/live-audit.json) — sanitized read-only identity,
  services, print history, MCU/stability and preservation facts.
* [live-stability-summary.json](../artifacts/phase3p/live-stability-summary.json) and
  [live-stability-samples.jsonl](../artifacts/phase3p/live-stability-samples.jsonl) — 31
  samples over 905.95 s; `ok=false` because the device was already unhealthy/paused.
* [feature-parity-matrix.csv](../artifacts/phase3p/feature-parity-matrix.csv) and
  [parity-summary.json](../artifacts/phase3p/parity-summary.json).
* [wiring graph/ledger](../artifacts/phase3p/wiring/wiring-findings.md) and
  [coverage-summary.json](../artifacts/phase3p/wiring/coverage-summary.json).
* [prioritized-gaps.csv](../artifacts/phase3p/prioritized-gaps.csv).
* Regression evidence:
  [Wi-Fi upload](../artifacts/phase3p/regression-wifi/findings.md),
  [Sprite extruder](../artifacts/phase3p/regression-sprite/findings.md) and
  [M25 pause/Resume](../artifacts/phase3p/regression-pause/findings.md) with its
  [real-module lab result](../artifacts/phase3p/regression-pause/pause-resume-lab.json).
* Phase 3O/RC9 offline baseline: [RC9 consolidation report](PHASE3O_RC9_CONSOLIDATION_REPORT.md)
  and [acceptance/recovery guide](PHASE3O_RC9_ACCEPTANCE_AND_RECOVERY_GUIDE.md).

**Raw private evidence, credentials, device serial/MAC, access-log addresses, private
G-code and full user history are not published.** Only sanitized summaries and hashes are
in the evidence artifacts. Raw audit output remains outside Git in the host private
workspace.

**Stop state:** audit and proposed remediation/testing plan only. No firmware was built or
flashed, no service was restarted, no device state was changed, no live POST/G-code/print
was issued, no user data was modified and no public release was made. The RC9 package
remains the existing candidate baseline; a new candidate is justified by SYSTEM-021 and the
owner regressions, but must be separately approved and validated. The owner must decide on
the physical MCU inspection/reconnection and the disposition of the paused job before any
further print acceptance.
