# Phase 3N-C continuation — RC8 activation, compatibility validation and stability

**Date:** 2026-12-31 UTC (activation 05:46Z; monitoring 05:57–06:44Z)

**Baseline:** `3ae1bf1` on `phase2d/native-builder-corrections`

**Target:** SonicPad `spad-d399` (`192.168.178.70`)

## Status: **RC8 activated and committed; MCU connected; one clean 15-minute stability window after a brief slot-2 restart transient in the first window**

After the owner reconnected the USB MCU cable, `/dev/serial/by-id/usb_serial_2`
re-enumerated as `ttyUSB1`, Klipper reconnected, and slot 2 reported `ready`
and `standby` (heaters at `0` target). The audited release-manager transaction
was then run with the health supervisor explicitly bounded to a **180 s**
trial timeout. The RC8 trial committed through the normal health path; no
markers were manually erased or faked.

No reflash, SWU, partition/bootenv change, MCU flash, heating, movement or
print was performed. Slot B and all user configuration/history were preserved.
Final physical printing acceptance is still **not claimed** and remains an
owner-gated physical protocol.

## 1. Activation sequence

| Time (UTC) | Event |
|---|---|
| 05:37:xx | USB CH341 adapter re-enumerated; `/dev/serial/by-id/usb_serial_2 -> ttyUSB1`; Klipper reconnected to `Printer is ready` |
| 05:39:53 | Preflight: slot 2 `idle`, `print_state=standby`, `safe_to_restart=true`, health `healthy=true`, `expected_offline_slots=[]`, no trial/pending/restart markers |
| 05:45:06 | Native health stopped; detached health supervisor started with **`--trial-timeout 180`** |
| 05:46:03 | `phase3_runtime_manager.py activate --root /mnt/UDISK/sonicpad --version rc8` started under the operation lock |
| 05:46:22 | Release-manager service restart completed (`rc=0`, all stop/start actions `rc=0`, stale UDS cleanup empty, no errors) |
| 05:46:52 | Health trial committed: `current=releases/rc8`, `trial=null`, `trial_result=committed`, `healthy=true`, `failure_streak=0`, compat `expected=true/ok=true` |
| 05:47:27 | Manual 180 s health stopped; native `/etc/init.d/sonicpad-health` procd instance restored, healthy on rc8 |
| 05:52:10 | Diagnostic `runtime-ready` refreshed atomically from `release=releases/rc7` to `release=releases/rc8` using the audited release helper |

The activation transaction preserved the previous release (`previous=releases/rc7`),
cleared the historical RC8 rejection marker through the manager, and left
`.phase3-trial`, `.phase3-pending`, `.phase3-restart-pending` and
`.phase3-activation-rejected` all absent.

Evidence: [activation result](../artifacts/phase3n-c/activation-run.json),
[trial watch log](../artifacts/phase3n-c/activation-trial-watch.log),
[native health restoration](../artifacts/phase3n-c/activation-native-health.txt),
[runtime-ready sync](../artifacts/phase3n-c/runtime-ready-sync.txt).

## 2. Final validation

| Area | Result |
|---|---|
| Active slot A | `/dev/mmcblk0p7`; rootfs marker `1.0.6.54.28-rc8`; `fw_printenv` unchanged (`bootA`/`rootfsA`/`A`/`1.0.6.54.28`) |
| Runtime pointers | `current=releases/rc8`, `previous=releases/rc7`; `runtime-ready` = `release=releases/rc8`, `seed_version=rc8`, `time=2026-12-31T05:52:10Z` |
| Markers | Trial, pending, restart-pending and activation-rejected all absent |
| Health | `current=rc8`, `healthy=true`, `failure_streak=0`, `infrastructure_ok=true`, `trial_result=null`, `restart_pending=false`, `expected_offline_slots=[]`, no errors; 708 samples at final snapshot |
| Klipper/MCU | Klipper `ready`; MCU `Loaded 155 commands` / `Configured MCU 'mcu' (1024 moves)`; software `v0.14.0+c9559fa`; serial `usb_serial_2 -> ttyUSB1`; slot 2 `standby`, heater targets 0 |
| Moonraker | All four ports 7125–7128 HTTP 200; slot 2 `klippy_connected=true`, `klippy_state=ready` |
| Compatibility | Klipper compat status `ok=true`, `slot=2`, patches `gcode_move`/`pause_resume`/`virtual_sdcard` all true, commands `M600`/`SWAP_RESUME` registered, errors `[]`, pid 22768; health gate `expected=true/ok=true`; Phase 3M.2 local event bridge installed; Moonraker compat log shows `phase3m2 history/timelapse compat installed` and `machine compat loaded ok=True` for all four current Moonraker instances (including post-transient pid 22747) |
| UI/API | nginx `/` 200; `/machine/multi_machine` 200 with one printer; direct backend machine and multi-printer APIs `code=0000`; `history/list` and `history/list_objs` count 5; UI history API 200 |
| Builder/OTA | Local builder `/health` `status=ok`, source commit `c9559fa…`; routing proxy `/__sonicpad_health` `status=ok`, `ota_isolation=true`, `bootguide_guard=true`, `dynamic_origin=true` |
| History | DB `job_history` rows **5/5/0/0** unchanged; history APIs return count 5 |
| Overlay | Merged and upper manifest `866b3c71…`; ledger `applied`, `changed=17`, `trusted_lower=true`; helpers at lower hashes; fixed migrator/service-control/printer-state installed |
| Slot B | SHA-256 before repair, after repair and after RC8 activation all `8f39f97d…`; unchanged |
| User data | 281→284 checksum entries: only expected runtime state files changed (`printerN_totaltime`, `printer2_stat`, `total_time.yaml`, client log, Moonraker SQLite journals/DBs). Printer config directories and G-code files unchanged; `job_history` counts unchanged (5/5/0/0) |

Evidence: [final validation](../artifacts/phase3n-c/final-validation.json),
[compatibility validation](../artifacts/phase3n-c/compatibility-validation.json),
[post-activation HTTP summary](../artifacts/phase3n-c/rc8-post-activation-http.json),
[slot B hashes](../artifacts/phase3n-c/slot-b-sha256.txt).

## 3. Stability monitoring

The read-only monitor
[`phase3n_c_stability_monitor.py`](../tools/phase3n_c_stability_monitor.py)
sampled the device every 30 s for 900 s. It only performs SSH status/log reads,
local HTTP GETs and `service_control verify`; it sends no G-code and changes
no service, pointer or configuration.

### Window 1 — 31 samples, 05:57:41–06:12:47Z

All samples were on `releases/rc8`, health true, infrastructure true,
compatibility OK, serial present, overlay trusted, UI OK, heaters at 0 target,
and history/slot superblocks unchanged. **One transient** occurred at
06:11:40Z: Moonraker port 7126 and Klipper slot 2 became briefly unavailable
for ~12 s and restarted; sample 28 failed the strict port/Klipper/printer
checks. Both returned ready/idle by 06:11:52Z. The kernel logged no USB
event, `service_control.log` logged no restart, health/trial/pending markers
stayed clear, and the health supervisor (5 s sampling) did not record a
failure streak. No root cause was identified in available firmware logs; the
restart is recorded as an unexplained stock/vendor slot-2 restart, not as a
passed sample. The strict window verdict is therefore **false**.

Evidence: [window1 summary](../artifacts/phase3n-c/stability-window1/stability-summary.json),
[samples](../artifacts/phase3n-c/stability-window1/stability-samples.jsonl),
[transient summary](../artifacts/phase3n-c/stability-transient-summary.json).

### Window 2 — 31 samples, 06:29:26–06:44:32Z

**All 18 strict checks passed:** current rc8, health true, all four Moonraker
ports, UI/backend status, Klipper ready, printer standby, heaters target zero,
compat OK, serial present, trusted overlay, no trial/pending/rejected markers,
service verify OK, slot-2 identity idle/ready/process/UDS, no Klipper
communication loss or additional MCU load, history counts unchanged, slot
superblocks unchanged, `runtime-ready` active rc8, and no sample errors.
**No recurrence** of the window-1 transient occurred during window 2 or in
the final validation snapshot.

Evidence: [window2 summary](../artifacts/phase3n-c/stability-window2/stability-summary.json),
[samples](../artifacts/phase3n-c/stability-window2/stability-samples.jsonl).

**Stability conclusion:** RC8 is operational, MCU-ready, compatible and
healthy. A single brief, self-recovered slot-2 Klipper/Moonraker restart was
observed in the first monitoring window and did not recur in the clean second
15-minute window. It remains recorded as an open observation for vendor/stock
service investigation; physical printing, heating, movement and the full
owner-supervised acceptance protocol were not performed.

## 4. Source change during continuation

`revival/tools/phase3_release.py` now calls the existing atomic
`sync_runtime_ready(root)` helper in `commit_trial()`. This keeps the
diagnostic marker truthful after an explicit `activate` trial commit instead
of waiting for the next reboot. A regression test was added to
`test_phase3n_rc8.py`; the full offline suite is **259 tests OK (skipped=1)**,
routing-proxy **24 OK**, real pinned Klipper catalog **49/49 OK**.

The new monitor script was smoke-tested against live RC8 and then used for the
two 15-minute windows. It does not alter device state.

## 5. Remaining work / next version

No reflash or new package was produced. The live RC8 rootfs remains the
historical package; the overlay, migrator, service-control, printer-state and
diagnostic marker are corrected in place in the persistent overlay/state.
Before a fresh release, the source fixes from Phase 3N-C (trusted-lower
bootstrap/helper closure, stale-UDS-safe service lifecycle, bounded recovery,
180 s trial default, and atomic runtime-ready refresh on commit) should be
folded into a new candidate, built and reviewed under separate owner approval.

Physical gates still requiring separate approval: real heater/motion/extrusion
and test print, calibration, power-loss/material-break, cameras/SLR/LIDA,
multi-MCU/batch printing, factory-reset/reseed, FEL recovery and the full
Section C protocol. The unexplained single slot-2 restart should be watched
for recurrence during owner use.
