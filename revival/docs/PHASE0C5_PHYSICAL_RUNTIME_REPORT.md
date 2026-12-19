# SonicPad Revival — Phase 0C-5 Physical Runtime Report

**Date:** 2026-12-20  
**Approved reviewed commit:** `c33bb61c70ca166586b19dd3dd42c939bbcd69f0`  
**Authorized scope:** one 600-second reversible physical runtime validation, with writes limited to `/mnt/UDISK/c3-physical/` and `/mnt/UDISK/.c3-physical-test/`  
**Final verdict:** **BLOCKED AT PREFLIGHT — the reviewed preflight refused to start; no physical runtime validation was executed.**  
**Physical runtime:** **not executed.** No 600-second test, no test root, no test process, no G-code, no physical printer access, no stock service restart/repair/configuration change, no firmware/USB/bootloader/partition operation.

## 1. Summary

The exact reviewed C4 scripts and the pinned C3 bundle were transferred and verified. The reviewed read-only preflight then failed because of the vendor's persistent `/sbin/swupdate-progress -w` process, which matches the preflight's broad `swupdate` process check. Read-only inspection found no active `swupdate` update process: only this boot-time progress watcher.

Because the reviewed preflight failed, the isolated runner was **not** started. All staged files were removed after verifying their ownership, and no test directory was ever created. Stock services and PIDs remained unchanged.

This report documents the attempted validation, the measured pre-test state, the preflight failure, the existing stock Klipper fault, and the exact cleanup verification.

## 2. Fresh read-only device preflight

Read-only observations before staging:

| Item | Measured value |
|---|---|
| Kernel/platform | Linux `4.9.191` aarch64, `#48 SMP PREEMPT`; device-tree model `sun50iw10` |
| Memory | `MemTotal 2,030,720 kB`; `MemFree 714,676 kB`; `MemAvailable 1,424,264 kB`; swap 0 |
| UDISK | `5,993,772 kB` filesystem; `36,948 kB` used; `5,940,440 kB` available |
| `/overlay` | `267,554 kB` available |
| `/rom` | `425,472 kB`; 100% used |
| Stock services | Moonraker processes: 4; Klipper (`klippy.py`) processes: 1; `klipper_mcu`: 1 |
| Stock ports | 7125, 7126, 7127, 7128 listening; test port 17125 not listening |
| Stock Klipper UDS | `/tmp/klippy_uds` |
| Active printing | Stock port 7125 `print_stats.state=standby`; filename empty; print duration 0.0 |
| Stock HTTP | 7125 `klippy_connected=true, state=error`; 7126–7128 `klippy_connected=false, state=disconnected` |
| Firmware update state | No active `swupdate` update process; persistent `/sbin/swupdate-progress -w` (PPID 1) was present |
| Authorized paths | `/mnt/UDISK/c3-physical` and `/mnt/UDISK/.c3-physical-test` absent |

The reviewed preflight requires four stock Moonraker processes, one stock Klipper process, one `klipper_mcu`, four stock Moonraker listeners, one stock `/tmp/klippy_uds*` socket, a free port 17125, the fixed bundle hash, and no `swupdate` process.

## 3. Existing stock Klipper error analysis

The stock Klipper process (PID 2314) is configured with `/mnt/UDISK//printer_config/printer.cfg`. The existing `klippy.log` contains:

```text
mcu 'mcu': Starting serial connect
mcu 'mcu': Unable to open serial port: [Errno 2] could not open port /dev/serial/by-id/usb_serial_1: [Errno 2] No such file or directory: '/dev/serial/by-id/usb_serial_1'
...
MCU error during connect
...
serialhdl.error: mcu 'mcu': Unable to connect
...
mcu.error: mcu 'mcu': Unable to connect
Once the underlying issue is corrected, use the
"FIRMWARE_RESTART" command to reset the firmware, reload the
config, and restart the host software.
Error configuring printer
```

**Assessment:** consistent with the configured printer MCU serial endpoint being absent or disconnected. There is no evidence here of a runtime, clock, Moonraker or host-simulator failure. The stock Klipper/MCU state was pre-existing; it was not repaired, restarted or reconfigured during this attempt. The pre-existing degraded baseline was accepted for the isolated test, but the host test could not start for the separate preflight reason below.

## 4. Script and bundle verification

Local workspace tools matched reviewed commit `c33bb61c70ca166586b19dd3dd42c939bbcd69f0` byte-for-byte. After transfer, the device hashes matched:

```text
50d1641aea410b803d8d35c6906470794372ee3f104e9316624e3528722aefff  c3_physical_lib.sh
0eef8e278888a159730acffca9ed80dbb69af4715a1f9c2afb576f887477e367  c3_physical_preflight.sh
1320db8029c96844c6be58d15ec9a67cd3d2522d936b6a5df01fbf941bc8b87d  c3_physical_run.sh
27e07659ae9dcba432f56b566d0a421d11cc82bd51e04199806bcc6955d220dc  c3_physical_rollback.sh
b071e06b0e71f4ef39e53c0ac7dfd1be5823e514de765399602ffb6de3e472dd  c3_physical_monitor.py
b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11  runtime.tar.gz
```

The staged bundle was 77,090,213 bytes. The fixed paths were created fresh; the staging directory did not exist beforehand.

## 5. Reviewed preflight result and blocker

Exact reviewed preflight output:

```text
PREFLIGHT: memory PSI unavailable (expected on Linux 4.9); using MemAvailable
PREFLIGHT: FAIL: swupdate process is running; refuse to test during an update
PREFLIGHT: stock services: moonraker=4 klipper=1 klipper_mcu=1 klippy_uds=1
PREFLIGHT: MemAvailable=1426272kB; UDISK free=5865128kB
PREFLIGHT: test root=/mnt/UDISK/.c3-physical-test; bundle=/mnt/UDISK/c3-physical/runtime.tar.gz
PREFLIGHT: test port=17125; fixed bundle SHA-256 validated
PREFLIGHT: RESULT=FAIL
```

Exit status was 1. Every other preflight condition reached before the update check passed, including the fixed SHA-256, archive layout, memory, disk, stock process/listener/UDS counts and free test port.

The failure is a **false positive in the reviewed preflight's broad check**:

```sh
if ps 2>/dev/null | grep -q '[s]wupdate'; then
```

The device has the normal vendor progress watcher `/sbin/swupdate-progress -w`, PID 2150, PPID 1, with process elapsed ~1660 minutes and `/proc/2150/stat` start time 1067 (approximately 10.7 seconds after boot; `/proc/uptime` was about 95,688 s). Read-only scanning found **no other `swupdate` process**. This is a persistent boot-time watcher, not an active firmware update.

No bypass was attempted: changing `PATH`, terminating the watcher, filtering `ps`, editing a reviewed script or skipping the preflight would violate the exact-reviewed-script and no-stock-change constraints. The runner also calls the same preflight and would have refused identically.

## 6. What was not executed

Because preflight failed, the following authorized test objectives were **not** attempted or validated:

- no 600-second isolated runtime; no `/mnt/UDISK/.c3-physical-test` was created;
- no CPython 3.12 execution on the vendor kernel;
- no Klipper v0.14.0 startup on the device;
- no Moonraker v0.11.0 readiness on the device;
- no clock-guard validation on the device;
- no simulated-printer ready state;
- no HTTP/WebSocket stability test;
- no runtime RSS/CPU measurement;
- no independent workstation monitor (memory, load, storage, listener isolation, clock behaviour);
- no test listener on port 17125 and no test process;
- no physical G-code or hardware/endpoint access.

These remain unverified physical-test objectives.

## 7. Cleanup and post-attempt verification

The staged directory contained exactly the five reviewed scripts and the pinned bundle. After the preflight failure, only those explicit files were removed, followed by `rmdir` of the now-empty directory. Verification output:

```text
STAGING_ABSENT
TEST_ROOT_ABSENT
no_test_listener
```

Post-attempt checks:

- Stock PIDs remained alive and unchanged: 1968, 2060, 2068, 2089, 2095, 2150, 2314.
- Stock Moonraker HTTP states remained unchanged: 7125 `connected=true, state=error`; 7126–7128 `disconnected`.
- No test process or 17125 listener remained.
- Stock configuration paths were not written by this attempt. Post-attempt configuration SHA-256 values (no pre-attempt baseline was captured) are recorded in `artifacts/phase0c5/stock-state-summary.txt`.
- UDISK available recovered from 5,865,128 kB while staged to **5,940,464 kB** after cleanup; the pre-staging value was 5,940,440 kB.
- No reboot, stock restart, firmware operation, package installation, bootloader/partition operation or configuration cutover was performed.

## 8. Resource usage

- Pre-test device resources: `MemAvailable=1,424,264 kB`; UDISK available `5,940,440 kB`; no swap.
- Test runtime resource usage (RSS/CPU/memory growth/disk growth): **not measured**, because the runtime was not started.
- No conclusion can be drawn from this attempt about CPython/Klipper/Moonraker resource consumption on the device.

## 9. Final verdict and required next action

**FINAL VERDICT: BLOCKED / NO-GO for this approved attempt. The isolated physical runtime validation was not executed.**

The blocker is a reviewed-preflight false positive on the normal vendor `/sbin/swupdate-progress -w` watcher, not an active firmware update. Before any retry:

1. correct the preflight's update-operation detection so it distinguishes an active `swupdate`/firmware update from the persistent vendor progress watcher;
2. independently review and re-rehearse that correction;
3. obtain a new explicit approval for a physical attempt; the prior authorization was consumed by this preflight-failure attempt and does not authorize a bypass or a second run.

No physical test, firmware flashing, USB update, bootloader/partition change, stock-service cutover, persistent installation or automatic progression to the next phase occurred. The preservation branch contains this failure report and sanitized evidence; physical readiness remains conditional on the preflight correction and a new approved window.
