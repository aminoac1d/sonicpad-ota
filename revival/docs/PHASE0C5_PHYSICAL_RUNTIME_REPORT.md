# SonicPad Revival — Phase 0C-5 Physical Runtime Report

**Date:** 2026-12-20  
**Final status:** **PASS — one approved 600-second reversible isolated physical runtime validation completed successfully.**  
**Reviewed preflight-correction commit:** `03032064e66b2cf9009a8c2739bcd8f522ef1127`  
**Final report commit:** the tip of the existing `phase0c3-hardening` branch containing this report.  
**Authorization:** one 600-second physical test only; writes restricted to `/mnt/UDISK/c3-physical/` and `/mnt/UDISK/.c3-physical-test/`.

No firmware flashing, USB update, bootloader/partition change, stock-service restart/repair/cutover, persistent installation or automatic progression to another phase occurred.

## 1. Outcome

The corrected update-safety preflight passed, and the exact corrected runner executed one 600-second isolated simulator test on the SonicPad. The test exited `0`, reported `C3_PHYSICAL_TEST_COMPLETED duration=600s; no G-code commands were sent`, and its owned test root was removed.

Key results:

- CPython **3.12.16 (cpython)** executed from the pinned C3 runtime on vendor Linux 4.9.191 aarch64.
- The selected bundled Klipper files match pinned **Klipper v0.14.0** source (`klippy.py`, `mcu.py`, `reactor.py`, `serialhdl.py`); Klipper started, loaded the host-simulator Linux MCU dictionary and configured the simulated printer.
- The selected bundled Moonraker source matches pinned **Moonraker v0.11.0** (`moonraker.py`); HTTP `/server/info` and `/printer/info` became ready.
- The clock guard produced sane monotonic and asyncio resolutions of **1e-9 s** while raw `clock_getres` remained invalid/large, confirming correct guard behavior on this device.
- HTTP and read-only WebSocket checks passed in all 61 ready-period independent monitor samples.
- Stock services remained untouched: stock PIDs, stock HTTP states, stock configuration hashes and pre-existing degraded Klipper state were unchanged.
- No active firmware update was present; only the verified passive `/sbin/swupdate-progress -w` watcher remained, and it was not stopped or modified.
- No physical printer/G-code access occurred; independent test-config checks found no hardware `/dev` references.
- Cleanup was verified: test root, staging directory, test processes and test listener are absent; UDISK space recovered; no reboot occurred.

One observation is recorded in §7: the internal monitor's nominal 5-second loop actually ran at approximately **7.65 seconds** average per check cycle because each comprehensive check takes time before the 5-second sleep. All 79 internal status checks reported no failures; this is a cadence observation, not a test failure.

## 2. Corrected preflight and offline validation

The first approved attempt was blocked because the Phase 0C-4 preflight used a broad `ps | grep '[s]wupdate'` check that matched the normal vendor `/sbin/swupdate-progress -w` watcher. That attempt never started the runner and was cleaned up; its evidence is retained under `artifacts/phase0c5/`.

The correction replaces the broad check with `c3_physical_update_check.sh`:

- scans `/proc/<pid>/exe`, `/proc/<pid>/comm` and `/proc/<pid>/cmdline`;
- allows only the exact executable + arguments combination `/sbin/swupdate-progress -w`;
- refuses real `swupdate` processes, active vendor wrappers (`swupdate_cmd.sh`, `swupdate_cmd_ab.sh`, `swupdate-client`, `ota-burn*`, `sysupgrade`), pending `swu_*` firmware-environment transitions and transient update marker files;
- refuses ambiguous/unreadable updater process identity or firmware-environment state;
- never stops, modifies or signals the passive watcher and never disables the update check.

The helper is called by preflight and by the five-second internal monitor. The corrected source was published as commit `03032064e66b2cf9009a8c2739bcd8f522ef1127`.

Offline validation after the correction:

- **13 scenarios / 108 checks, all passing** under the device BusyBox shell with the actual pinned C3 bundle in disposable arm64 containers.
- The original 11 scenarios (`normal`, `existing-dir`, `wrong-hash`, `archive-layout`, `port-collision`, `failed-startup`, `memory-pressure`, `interruption`, `rollback-sigkill`, `duplicate`, `keep-rollback`) all passed again.
- `update-regression` passed 8 update-state cases: no updater, passive watcher alone, real `swupdate`, watcher + active updater, active vendor wrapper, pending update transition, ambiguous updater identity, unreadable firmware environment.
- `update-abort` started a simulated active updater after the runtime became ready; the internal monitor detected it and the runner aborted and removed the owned root safely.

Evidence: `artifacts/phase0c4/rehearsal/results/summary.json` and per-scenario logs.

## 3. Physical run scope and timeline

Actual approved execution used the reviewed fixed paths and options:

```sh
C3_PHYSICAL_TEST_CONFIRM=YES C3_DURATION=600 C3_KEEP_TEST_DIR=0 \
  PYTHONDONTWRITEBYTECODE=1 \
  /bin/sh /mnt/UDISK/c3-physical/c3_physical_run.sh
```

`PYTHONDONTWRITEBYTECODE=1` was added to prevent Python bytecode writes into staging; it does not bypass any C3 safety check.

- Staged files: six corrected scripts + pinned bundle, with hashes matching corrected commit `0303206`.
- Bundle SHA-256: `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`.
- The reviewed preflight returned `RESULT=PASS`, including `update-state safety: SAFE ... verified passive vendor /sbin/swupdate-progress -w watcher present`.
- The runner started, extracted the bundle, started the simulated runtime, reported `C3_PHYSICAL_TEST_READY port=17125 duration=600s`, completed after 600 seconds, and cleaned up.
- Workstation orchestrator measured 668.8 seconds from runner launch to exit (preflight/extraction + 600-second test + cleanup). Independent ready samples span **599.97 seconds**.

## 4. Device/test-runtime evidence

### CPython, Klipper and Moonraker

- `klippy.log`: `Python: '3.12.16 (main, Dec 15 2026, 20:41:41) [Clang 23.1.3 ]'`; `Starting Klippy...`; loaded Linux MCU `149 commands`; `Configured MCU 'mcu' (500 moves)`.
- `printer.info`: `state=ready`, `state_message="Printer is ready"`, `cpu_info="4 core ARMv8 Processor rev 4 (v8l)"`.
- `server.info`: `klippy_connected=true`, `klippy_state=ready`, API version `1.5.0`.
- Runtime-reported `Git version: '?'`, `software_version="?"` and `moonraker_version="?"` because the packaged source trees lack VCS/package metadata. The bundled source files match the pinned Klipper v0.14.0 and Moonraker v0.11.0 archives (hashes in `artifacts/phase0c5/version-source-verification.txt`).
- Non-fatal minimal-simulator warnings: missing optional Klippy requirements `display_status`, `virtual_sdcard`, `pause_resume`; Moonraker `file_manager` path/deprecation warnings. They did not prevent ready state or health checks.

### Clock guard

Independent test-runtime probes reported:

- Python: `3.12.16`, implementation `cpython`, executable under the owned test runtime.
- Guarded `time.get_clock_info('monotonic').resolution`: **1e-09 s**.
- `asyncio` loop `_clock_resolution`: **1e-09 s**.
- Raw `time.clock_getres(CLOCK_MONOTONIC)` values remained invalid/erratic: for example `2141257442.63`, `-705841928.22`, `7834838125.65`, `-3238950395.84` seconds across samples.

This confirms the guard is active on vendor Linux 4.9.191 and reports sane resolutions despite the invalid raw kernel result.

### HTTP, WebSocket and listener isolation

- 61 independent ready-period samples; HTTP `/server/info` and `/printer/info` returned 200 and ready state in every ready-period sample.
- Read-only WebSocket upgrades and `server.info` JSON-RPC queries succeeded in all **61/61 ready-period samples**.
- Two pre-ready samples had connection-refused WebSocket/listener results while the test root existed and Moonraker was still starting; these are startup transients, not ready-period failures.
- 0 ready-period listener-isolation failures: test listener was loopback `127.0.0.1:17125`, owned by the test Moonraker process, with no unexpected IPv6 listener.
- The test config had no forbidden physical `/dev` references in both `printer.cfg` and `moonraker.conf`.

### Stock services and update activity

- Stock process identities: 4 Moonraker, 1 Klipper (`klippy.py`) and 1 `klipper_mcu`; PIDs and start times unchanged from before staging through post-cleanup.
- Stock HTTP states unchanged before, during and after:

  | Port | HTTP | klippy_connected | klippy_state |
  |---|---|---|---|
  | 7125 | 200 | true | error |
  | 7126 | 200 | false | disconnected |
  | 7127 | 200 | false | disconnected |
  | 7128 | 200 | false | disconnected |

- The pre-existing Klipper failure remains the missing configured `/dev/serial/by-id/usb_serial_1` endpoint / disconnected printer MCU. It was not repaired, restarted or modified.
- No active `swupdate`/updater/wrapper or pending update transition was observed; only the passive `/sbin/swupdate-progress -w` watcher remained. Independent update monitoring reported no active events.
- Stock configuration integrity: SHA-256 values for the five existing stock config files matched exactly before staging and after cleanup:

  ```text
  30d5643ba62abb67a7db59b2340fd386b40252347dda494854ffb2b9a930e182  /mnt/UDISK/printer_config/printer.cfg
  a32b0879963a577c333792c30a58814a50cc03343497f6ea05fa835040c2f6bd  /mnt/UDISK/printer_config/moonraker.conf
  e43940c374a1c4e6d13cc282c2eaa0575a2e9e8107c6f8516cfe35a3370a50d7  /mnt/UDISK/printer_config2/moonraker.conf
  8101f52d7ae5a8cf57141f61fe27edf02dcac9c498542361fb6808c5401e2d81  /mnt/UDISK/printer_config3/moonraker.conf
  15b8805522a07c4a0983c6db9958c5e2d6330330936e914f363ed16beb6d0902  /mnt/UDISK/printer_config4/moonraker.conf
  ```

## 5. Resource usage

Independent monitor samples (10-second cadence, 72 samples; baseline/pre-test and post-cleanup probes):

- Memory available: baseline ~1,413,408 kB; minimum during test **1,336,360 kB**; monitor memory never approached the 524,288 kB abort threshold.
- UDISK free: baseline ~5,940,412 kB; minimum while the 77 MB bundle and 245 MB test tree were present **5,602,744 kB**; post-cleanup **5,940,368 kB** (recovered).
- Test directory: 245,530,000 bytes (~234.2 MiB) at final observation; internal monitor growth since monitor start **63 KiB** (limit 131,072 KiB).
- 1-minute load average: maximum **2.70**, average **1.04** (4-core device).
- Runtime processes during the ready span:

  | Process | PIDs stable? | Max RSS | Average CPU (process ticks / 600 s) |
  |---|---|---|---|
  | Klipper | yes | 35,508 kB | 0.17% (1.01 CPU-s) |
  | Moonraker | yes | 52,128 kB | 1.24% (7.43 CPU-s) |
  | Internal monitor | yes | 22,664 kB | 6.15% (36.28 CPU-s) |

The monitor CPU reflects the 5-second (measured ~7.65-second cycle) full monitoring logic, including stock HTTP checks and update classification.

## 6. Cleanup and final verification

- Runner cleanup reported: `CLEANUP: stopped test processes and removed owned test root /mnt/UDISK/.c3-physical-test`.
- Test root and test listener 17125 are absent; no test process remains.
- Staging directory contents were verified as exactly the six corrected scripts and the pinned bundle, then removed by explicit filenames and `rmdir`; `/mnt/UDISK/c3-physical` is absent.
- Stock PIDs and HTTP states are unchanged; stock config hashes are identical; no stock restart/repair occurred.
- Stock Klipper remains in its accepted pre-existing error/disconnected state.
- UDISK free space recovered to 5,940,368 kB after staging removal.
- No reboot occurred (stock process identities and uptime continued; no recovery shortcut was used).
- All logs needed for this report were collected to the workstation before/independent of cleanup via periodic independent monitor snapshots.

## 7. Failures, deviations and observations

1. **First attempt blocked by false positive (resolved):** the reviewed Phase 0C-4 preflight rejected the normal vendor `/sbin/swupdate-progress -w` watcher. Corrected detection was reviewed, regressed, published, and successfully used for this physical run.
2. **Internal monitor cadence:** nominal 5-second sleep plus check work produced 79 status checks over 596.8 seconds (average **7.65 s**, min 7.50 s, max 8.06 s). All checks had empty failures lists. Continuous monitoring was active, but strict 5-second cadence is not met and should be corrected in a later change if required.
3. **Independent monitor raw flags:** the monitor summary's raw `stock_pid_changes=2` was caused by transient `awk` archive-validator processes whose command text contained `moonraker.py`; actual stock PIDs never changed. The two raw WebSocket/listener flags occurred only before test readiness during startup. Ready-period failures were **0**.
4. **Version metadata absent:** runtime `Git version`/`software_version`/`moonraker_version` reported `?`. Pinned source-file hashes verify Klipper v0.14.0 / Moonraker v0.11.0; this is a metadata-packaging observation, not a startup failure.
5. **Minimal-simulator warnings:** optional Klippy modules `display_status`, `virtual_sdcard`, `pause_resume` are not installed and Moonraker reports deprecated/minimal path settings; readiness and read-only API/WebSocket operation succeeded.
6. **Pre-existing stock Klipper fault:** unchanged and accepted before the run; missing configured printer MCU serial endpoint. Not a Phase 0C-5 regression.

## 8. Final verdict

**PASS for the single approved 600-second reversible isolated physical runtime validation.**

The pinned C3 runtime ran under CPython 3.12 on vendor Linux 4.9.191 with the simulated dictionary, correct clock-guard behavior, ready Moonraker/Klipper HTTP status, stable read-only WebSocket and listener isolation. Stock services, configuration and the pre-existing disconnected-printer baseline were preserved. Update monitoring was active and no actual update occurred. No physical G-code or printer/hardware endpoint was accessed. The test completed, cleaned up and verified; **firmware deployment, stock cutover, persistent installation and further phases remain unauthorized.**

## 9. Evidence

- **Corrected commit:** `03032064e66b2cf9009a8c2739bcd8f522ef1127` on `phase0c3-hardening`
- **Final report commit:** branch tip containing this report
- Physical runner console: `artifacts/phase0c5/physical-test/runner-console.log`
- Independent monitor summary: `artifacts/phase0c5/physical-test/monitor/summary.json`
- Sanitized analysis: `artifacts/phase0c5/physical-test/analysis-sanitized.json`
- Final sampled logs: `artifacts/phase0c5/physical-test/final-klipper.log`, `final-moonraker.log`, `final-monitor.log`
- Version/source verification: `artifacts/phase0c5/version-source-verification.txt`
- Preflight and staging hashes: `artifacts/phase0c5/reviewed-preflight-retry.txt`, `device-staged-hashes-final.txt`
- Stock config integrity: `artifacts/phase0c5/config-hashes-before-staging-final.txt`, `config-hashes-after-cleanup.txt`
- Cleanup/storage: `artifacts/phase0c5/staging-cleanup-final.txt`, `storage-after-cleanup.txt`
- Offline correction/rehearsal: `artifacts/phase0c4/rehearsal/results/summary.json`
