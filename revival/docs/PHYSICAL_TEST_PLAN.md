# SonicPad Revival — Phase 0C-4 Physical Test Plan

**Status: the corrected Phase 0C-5 retry successfully completed one approved 600-second isolated physical runtime validation. See [PHASE0C5_PHYSICAL_RUNTIME_REPORT.md](PHASE0C5_PHYSICAL_RUNTIME_REPORT.md).**  
**Date:** 2026-12-20  
**Supersedes:** the Phase 0C-3 physical-test plan for execution purposes.  
**Constraints:** no device writes, flashing, restarts, package installation, printer commands or hardware experiments were performed. No physical time is authorized by this document.

## 1. Objective

Validate Candidate A on the real SonicPad (Allwinner R818, Linux 4.9.191, glibc 2.23) with a reversible, isolated, localhost-only simulation while preserving every stock service and configuration. The test uses only the Klipper host-simulator dictionary and read-only API/status queries. It sends **no G-code** (no heating, movement, extrusion, homing, fan or other hardware-related commands) and reads/writes no physical printer endpoint.

## 2. Fixed, validated layout

Phase 0C-4 removes path/port/hash overrides. The following are fixed and checked before any write:

| Item | Fixed value |
|---|---|
| Test root | `/mnt/UDISK/.c3-physical-test` (must be absent; atomic `mkdir`; unique owner marker) |
| Test port | `127.0.0.1:17125` |
| Runtime bundle | `/mnt/UDISK/c3-physical/runtime.tar.gz` |
| Bundle SHA-256 | `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11` (mandatory) |
| Deployment directory | `/mnt/UDISK/c3-physical/` (real directory, not a symlink) |
| Scripts | `c3_physical_lib.sh`, `c3_physical_preflight.sh`, `c3_physical_run.sh`, `c3_physical_rollback.sh`, `c3_physical_monitor.py`, `c3_physical_update_check.sh` |
| Preflight memory/disk minima | 786,432 KiB (768 MiB) available memory; 1,048,576 KiB (1 GiB) UDISK free |
| Monitor abort minima | 524,288 KiB (512 MiB) memory; 524,288 KiB UDISK free; 131,072 KiB (128 MiB) test-directory growth |
| Allowed run settings | `C3_PHYSICAL_TEST_CONFIRM=YES`, `C3_DURATION` (1–3600, default 300), `C3_KEEP_TEST_DIR` (0/1, default 0); rollback: `C3_CONFIRM_ROLLBACK=YES` |

Path/port/hash/threshold environment overrides (`C3_TEST_ROOT`, `C3_BUNDLE`, `C3_BUNDLE_SHA256`, `C3_PORT`, `C3_MIN_MEM_KB`, `C3_MIN_DISK_KB`, and related preflight names) are rejected. The test root and test port are not operator-selectable.

The archive is validated before extraction: the SHA-256 is mandatory and exact; every member must be under `sonicpad-runtime/`; paths containing `..` or absolute paths are rejected; only regular-file, directory and safe relative symlink members are accepted; symlink targets must stay within `sonicpad-runtime/`; and all required C3 executable/config/library paths must be present.

## 3. Corrections from the Phase 0C-3 review

1. **Destructive cleanup:** the EXIT trap is installed only after read-only validation, atomic `mkdir` of the fixed root, and creation of a unique owner marker. The old broad cleanup cannot run on a preflight failure. Cleanup verifies the marker token before stopping processes or removing files; pre-existing directories and symlinks are refused and left untouched.
2. **Klipper path:** actual bundle layout verified: cwd is `$R/klipper`, executable is `$R/klipper/klippy/klippy.py`, Moonraker is `$R/moonraker/moonraker/moonraker.py`, dictionary is `$R/dict/klipper.dict`, Python is `$R/python/bin/python3.12`, private library is `$R/lib/libsodium.so.18`. These paths are checked after extraction.
3. **No G-code:** all heating, movement, extrusion, homing and auxiliary G-code commands were removed. The runner uses only read-only HTTP status queries (`/server/info`, `/printer/info`) and process/listener/filesystem checks. No `/printer/gcode/script` call exists in the runner or monitor.
4. **Continuous monitoring:** a five-second Python monitor under the private runtime checks memory/PSI, stock service PIDs/commands/listeners/HTTP/UDS, test process identity and health, test listener ownership and loopback-only binding, unexpected physical-device file descriptors/config references, UDISK free space and test-directory growth. Any failure writes `MONITOR_FAILURE`; the parent aborts and cleans up.
5. **Mandatory SHA-256:** the exact C3 bundle hash above is hardcoded; missing, mismatched or non-regular/symlink bundle paths are rejected before extraction. Archive layout is also checked before extraction.
6. **Cleanup/rollback hardening:** PID files are paired with `/proc/<pid>/stat` start times and command-line ownership; PID reuse causes no kill. Shutdown is bounded TERM then KILL with termination confirmation before removal. `HUP/INT/TERM` traps handle interruption; an active runner blocks manual rollback; a separate rollback helper recovers an interrupted/hard-killed run.
7. **Offline rehearsal:** see [PHASE0C4_PHYSICAL_RUNNER_REHEARSAL_REPORT.md](PHASE0C4_PHYSICAL_RUNNER_REHEARSAL_REPORT.md) for the corrected runner exercised in a disposable arm64 Docker environment with the actual C3 bundle and the device BusyBox shell. The current suite contains the original 11 scenarios plus `update-regression` (8 update-state cases) and `update-abort`; all 13 scenarios / 108 checks pass. The scenarios include normal execution, existing-directory refusal, incorrect hash, malformed archive, port collision, failed startup, memory pressure, interruption, rollback after SIGKILL, duplicate execution, keep/rollback, update-state regressions and monitor update-activity abort.
8. **Read-only device readiness:** see the readiness section below; no runtime bundle or scripts were copied to the device and no physical runtime was executed.

The preflight update-state check now uses `c3_physical_update_check.sh`, which reads `/proc/<pid>/exe`, `/proc/<pid>/comm` and `/proc/<pid>/cmdline`, plus the vendor firmware environment and transient update state files. It recognizes only the exact persistent vendor `/sbin/swupdate-progress -w` invocation as passive; real `swupdate` processes, active wrappers, pending `swu_*` transitions and ambiguous/unreadable update state are refused. No process is stopped or modified; the watcher is left untouched.

## 4. Preflight (read-only)

```sh
sh /mnt/UDISK/c3-physical/c3_physical_preflight.sh
```

Preflight makes no writes and does not install a trap. It verifies root privileges, `/mnt/UDISK` and `/rom` mounts, available memory and UDISK space, fixed paths, required BusyBox applets, the mandatory bundle SHA-256 and archive layout, free test port 17125, stock Moonraker ports 7125–7128 listening, the stock process/UDS baseline, and the read-only update-state safety classification. It reports `RESULT=PASS` or `RESULT=FAIL` and exits nonzero on failure.

## 5. Reversible isolated runner

After explicit approval and staging of the fixed bundle/scripts:

```sh
C3_PHYSICAL_TEST_CONFIRM=YES C3_DURATION=300 C3_KEEP_TEST_DIR=0 \
  sh /mnt/UDISK/c3-physical/c3_physical_run.sh
```

The runner:

1. invokes the same read-only preflight and revalidates the fixed layout, mandatory SHA-256 and archive before writing;
2. creates the fixed test root atomically, writes a unique UUID-based ownership marker and installs the cleanup traps;
3. extracts the verified bundle and validates the actual Python, Klipper, Moonraker, dictionary and private library paths;
4. snapshots stock services/services states before starting test processes;
5. generates only a minimal `kinematics: none` simulator config and a loopback-only Moonraker config;
6. starts Klipper with `-d` host-simulator dictionary debug mode and Moonraker on fixed loopback port 17125;
7. waits for `/server/info` `klippy_connected=true`/`klippy_state=ready` and `/printer/info` `state=ready`; startup listener ownership is checked; a foreign listener or died process aborts immediately;
8. starts the five-second continuous monitor and requires `MONITOR_READY`;
9. waits `C3_DURATION` seconds while checking monitor failure and test/monitor process identity; then confirms final health;
10. on success or failure, stops only identity-verified test processes with bounded TERM/KILL, checks no process still references the test root, verifies the ownership token, and removes only the owned test root (or keeps it for logs with `C3_KEEP_TEST_DIR=1`).

### Monitor checks (every five seconds)

- `MemAvailable` ≥ 524,288 KiB; if `/proc/pressure/memory` exists, PSI thresholds; the device currently has no PSI file (Linux 4.9), so available-memory fallback is used.
- Every baseline stock Moonraker/Klipper/klipper_mcu PID still exists with the same start time and command line; stock ports 7125–7128 remain listening and HTTP `/server/info` responds 200; stock `/tmp/klippy_uds*` sockets remain.
- Test Klipper and Moonraker PIDs match recorded start times/command lines; test health endpoints are ready.
- Test port listener is loopback `127.0.0.1` only, exactly one IPv4 listener, its socket inode belongs to the test Moonraker process, and no unexpected IPv6 listener exists.
- Update-state safety classification every five seconds; any active updater/wrapper, pending update state or ambiguous/unreadable update state aborts the test. The exact passive `/sbin/swupdate-progress -w` watcher remains allowed and untouched.
- Generated configs and test process command lines contain no forbidden physical `/dev`/CAN references; test process file descriptors contain no unexpected `/dev` device nodes.
- UDISK free space ≥ 524,288 KiB and test-directory growth since monitor start ≤ 131,072 KiB.

The monitor writes `MONITOR_READY`, status lines with measurements, and on failure `MONITOR_FAILURE` with the reason. The runner aborts on `MONITOR_FAILURE`, a monitor death, a test process death or final health failure.

## 6. Stock-service baseline

The read-only device check observed four stock Moonraker processes, one stock `klippy.py` process, one `klipper_mcu` process, listeners on ports 7125–7128 and one stock `/tmp/klippy_uds` socket. All four stock Moonraker HTTP health endpoints return 200, but the pre-existing Klipper states are **degraded**: port 7125 reports `klippy_connected=true, klippy_state=error`; ports 7126–7128 report disconnected.

The runner snapshots this baseline and requires process/port/UDS/HTTP continuity; it does **not** require stock Klipper to become ready because that condition was already absent before any Phase 0C-4 work. The physical-test approval should explicitly accept this pre-existing degraded baseline; an independent reviewer may choose to hold execution until stock Klipper health is addressed, but Phase 0C-4 performed no stock service restart or repair.

## 7. Cleanup, interruption and exact rollback

- Normal and failed runs: cleanup stops only PIDs whose recorded start time and command line still identify the test root; it refuses removal if termination is not confirmed or any process still references the test root. Counters are bounded (10 s TERM, 5 s KILL).
- Signals: `EXIT`, `HUP`, `INT`, `TERM` trigger the same cleanup.
- Manual rollback after interruption/hard kill:

```sh
C3_CONFIRM_ROLLBACK=YES C3_KEEP_TEST_DIR=0 \
  sh /mnt/UDISK/c3-physical/c3_physical_rollback.sh
```

Rollback requires the fixed root to be a real directory with the ownership marker, refuses while the recorded runner is still active, stops identity-verified test processes, refuses removal while any process references the root, then removes only the owned root. It never stops or modifies stock services or startup scripts.

## 8. Offline rehearsal

The corrected scripts were executed under the device BusyBox shell in disposable arm64 containers using the actual C3 bundle, mock stock services matching the observed baseline, an offline `/sbin/fw_printenv` mock, and isolated `/mnt/UDISK`/`/rom` tmpfs mounts. All 11 original scenarios plus `update-regression` and `update-abort` passed (13 scenarios / 108 checks). All scenarios and results are in [PHASE0C4_PHYSICAL_RUNNER_REHEARSAL_REPORT.md](PHASE0C4_PHYSICAL_RUNNER_REHEARSAL_REPORT.md); logs and machine-readable results are under `artifacts/phase0c4/rehearsal/results/`.

The physical Phase 0C-5 retry then ran one 600-second test with the pinned bundle, passed preflight/runtime health/update monitoring, preserved stock services and configuration, and cleaned up. Measured results and the observation about the internal monitor's actual ~7.65-second check cycle (nominal 5-second sleep plus check work) are recorded in [PHASE0C5_PHYSICAL_RUNTIME_REPORT.md](PHASE0C5_PHYSICAL_RUNTIME_REPORT.md).

## 9. Device readiness (read-only)

Measured on 2026-12-19 without copying or executing the runtime: `MemAvailable=1,433,368 KiB` of 2,030,720 KiB total (swap 0); UDISK free=5,940,556 KiB (5.67 GiB) of 5,993,772 KiB; `/overlay` free=267,554 KiB; `/rom` 100% used; no `/proc/pressure/memory`; `/proc/sys/kernel/random/uuid` available.

The planned thresholds are realistic: preflight 768 MiB leaves ~632 MiB available-memory headroom over the observed baseline, and 1 GiB UDISK preflight leaves ~4.66 GiB headroom; monitor abort thresholds of 512 MiB memory/disk leave further margin. The target has no PSI memory file, so the monitor’s documented MemAvailable fallback is the applicable pressure signal. Stock service health is the pre-existing degraded state described above; the bundle and test paths are **not staged** on the device (`/mnt/UDISK/c3-physical` and `/mnt/UDISK/.c3-physical-test` do not exist).

## 10. Exact physical execution scope requested for independent review

**Not performed in Phase 0C-4.** If approved, the *only* physical scope would be:

- stage `/mnt/UDISK/c3-physical/runtime.tar.gz` with SHA-256 `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11` and the fixed helper scripts;
- run the read-only preflight;
- run the isolated simulator test on `127.0.0.1:17125` for a reviewed duration (default 300 s), with no G-code and no physical printer device;
- keep stock `/etc/init.d`, `/usr`, `/overlay`, `/rom` and `/mnt/UDISK/printer_config*` untouched;
- leave only the owned test root until automatic removal, or collect logs and run the rollback helper if interrupted;
- write no firmware, perform no reboot/restart/package installation, and make no network exposure beyond localhost.

No physical USB installation, firmware flash, stock-service restart or printer command is authorized by this plan.

## 11. Stop conditions

Stop and roll back if any stock service PID/port/UDS/HTTP changes, any test process/listener identity is unexpected, the test port is non-loopback or foreign-owned, any physical `/dev` device access is observed, memory/disk thresholds or growth limits fail, the monitor/parent health check fails, or the operator loses confidence in scope. Never use broad `pkill` names or delete unowned test paths.
