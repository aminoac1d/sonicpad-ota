# SonicPad Revival — Phase 0C-4 Physical Runner Corrections and Offline Rehearsal

**Date:** 2026-12-19  
**Reviewed published commit:** `3a9648dc802a65ebf4ef1f88d5e98810e1a981ad` (`phase0c3-hardening`)  
**Status:** corrections made and rehearsed offline; physical runtime **not executed**; no device writes, flashing, restarts, package installations or printer commands.

## 1. Outcome

All nine Phase 0C-4 findings were addressed in the corrected runner set:

- fixed, validated test root and fixed bundle/port/hash/thresholds;
- atomic root creation with a unique owner marker and ownership-checked cleanup;
- verified real C3 archive layout and Klipper/Moonraker/dictionary/Python/library paths;
- no G-code of any kind in the physical runner or monitor;
- five-second continuous monitoring with automatic abort;
- mandatory fixed SHA-256 plus pre-extraction archive-layout validation;
- start-time/command-line-verified, bounded process cleanup and rollback;
- full offline rehearsal with the actual C3 bundle under the device BusyBox shell;
- read-only device readiness measurements and realistic thresholds.

The corrected scripts were exercised by **11 offline scenarios / 87 checks, all passing**. The physical test remains unexecuted and the fixed bundle/scripts are not staged on the device.

## 2. Corrections by review finding

### 2.1 Destructive cleanup risk

- Fixed root: `/mnt/UDISK/.c3-physical-test`. Root, bundle, port, SHA-256 and thresholds are now fixed; override-like environment variables are rejected.
- Path validation rejects symlinks and existing test roots; `/mnt`, `/mnt/UDISK` and `/mnt/UDISK/c3-physical` must be real directories; bundle, library and monitor files must be regular non-symlink files.
- The test root is created with atomic `mkdir` only after all read-only validation passes. A unique UUID-based token and owner marker are written; the EXIT/signal traps are installed only afterward.
- Cleanup verifies the marker magic and token before doing anything. It removes only the owned root; preflight failure installs no trap and never deletes pre-existing files. A symlink root is refused.
- Owner marker records the creating runner PID and start time; rollback refuses while that runner is still active.

### 2.2 Klipper and archive layout paths

Actual C3 bundle inspection confirmed and the runner now validates after extraction:

| Role | Correct path |
|---|---|
| Python | `/mnt/UDISK/.c3-physical-test/runtime/sonicpad-runtime/python/bin/python3.12` |
| Klipper working directory | `.../sonicpad-runtime/klipper` |
| Klipper executable | `.../sonicpad-runtime/klipper/klippy/klippy.py` |
| Moonraker executable | `.../sonicpad-runtime/moonraker/moonraker/moonraker.py` |
| Dictionary | `.../sonicpad-runtime/dict/klipper.dict` |
| Private library | `.../sonicpad-runtime/lib/libsodium.so.18` |
| Guard/site packages | `.../sonicpad-runtime/site/guard/sitecustomize.py`, `site/klipper/`, `site/moonraker/`, `site/python-can/` |

The Phase 0C-3 runner’s `KDIR=.../klipper/klippy` plus `klippy/klippy.py` command was wrong; the corrected command uses cwd `.../klipper` and the absolute `klippy/klippy.py` path. Private library path is included in `LD_LIBRARY_PATH`.

### 2.3 No hardware G-code

All `M104`, `M140`, `G4`, `M114`, `M106`, `M107` and other command traffic was removed. The runner only issues read-only HTTP `GET /server/info` and `GET /printer/info` health queries and reads process/listener/filesystem state. The offline rehearsal additionally asserts that the runner/monitor/lib/preflight/rollback scripts contain no `/printer/gcode`, G1/G4 or heating/homing/fan command patterns. No physical printer hardware or MCU is accessed.

### 2.4 Five-second continuous monitoring

`c3_physical_monitor.py` runs under the private C3 runtime and checks every five seconds:

- `MemAvailable` and optional `/proc/pressure/memory` PSI (the actual device has no PSI file; MemAvailable fallback is documented);
- baseline stock Moonraker/Klipper/klipper_mcu PIDs, start times and command lines;
- stock ports 7125–7128 listening, stock `/tmp/klippy_uds*` sockets, and stock HTTP `/server/info` 200;
- test Klipper/Moonraker PID identity and commands; test `/server/info` and `/printer/info` ready;
- exactly one loopback-only IPv4 test listener on 17125, no IPv6 listener, and socket inode ownership by the test Moonraker process;
- no forbidden `/dev`/CAN references in generated configs or test command lines; no unexpected test `/dev` file descriptors;
- UDISK free space ≥ 524,288 KiB and test-directory growth ≤ 131,072 KiB since monitor start.

Failure writes `MONITOR_FAILURE` and exits; the parent aborts, shuts down test processes with identity checks, and removes only the owned directory. Startup now also checks listener ownership so a foreign port holder aborts promptly.

### 2.5 Mandatory SHA-256 and archive paths

- Expected SHA-256 is hardcoded: `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`.
- No environment override can supply or skip the expected hash.
- Preflight and runner require a regular non-symlink bundle, compute the hash, and compare exactly before extraction.
- Archive validation rejects absolute or `..` paths, non-`sonicpad-runtime/` top-level entries, unsupported member types, unsafe symlink targets, and any missing required layout path. The actual bundle passes; a synthetic unsafe-symlink archive is rejected.

### 2.6 Process cleanup and rollback

- PID files are paired with process start time from `/proc/<pid>/stat` and command line ownership.
- Identity is rechecked before every signal; PID reuse is not killed.
- Shutdown is bounded: TERM up to 10 s, then KILL up to 5 s; cleanup refuses file removal until process termination is confirmed and no process still references the test root.
- `HUP/INT/TERM` and EXIT all reach the ownership-checked cleanup path.
- Duplicate execution is refused by preflight/atomic root ownership.
- Manual rollback requires the owner marker, refuses while the recorded runner is active, stops only identity-verified test processes, and never touches stock services or startup scripts.

## 3. Offline rehearsal environment

- **Image:** disposable arm64 Docker container built from the local `sp-runtime:c3` image; no network (`--network none`).
- **Runtime under test:** the actual C3 bundle, SHA-256 `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`, copied to the fixed path inside an ephemeral 2 GiB `/mnt/UDISK` tmpfs.
- **Shell:** device BusyBox shell (`busybox sh`) and BusyBox applets; BusyBox SHA-256 `f368f769295c2d07dc7df213c494db4e0f6a55bca29fbdaf14aa98d61d1b8cf0`.
- **Stock services:** mock processes matching the observed baseline: 4 Moonraker HTTP services on 7125–7128, one Klipper UDS `/tmp/klippy_uds`, one klipper_mcu process; states match the real pre-test degraded pattern (7125 error, 7126–7128 disconnected).
- **Run:** each scenario uses a fresh container, real bundle, real corrected scripts, sentinel files outside the test root, and stock-service verification after the test. Offline only; no physical device contact.
- **Host orchestration:** `tools/c3_phase0c4_rehearsal.py`; container driver and mocks under `artifacts/phase0c4/rehearsal/`.

### Rehearsal results

`artifacts/phase0c4/rehearsal/results/summary.json` records `REHEARSAL_ALL_OK=True`.

| Scenario | Result | Key demonstrated checks |
|---|---|---|
| normal | pass, 7 checks | actual bundle runs under BusyBox; health; no G-code; owned root removed; stock and sentinels unchanged |
| existing-dir | pass, 8 checks | pre-existing root refused and its sentinel preserved; outside sentinels/stock unchanged |
| wrong-hash | pass, 7 checks | SHA-256 mismatch refused before root creation |
| archive-layout | pass, 8 checks | unsafe-symlink archive rejected; actual archive accepted |
| port-collision | pass, 7 checks | occupied test port refused before root creation |
| failed-startup | pass, 7 checks | delayed foreign listener after root creation detected; startup aborted; owned root removed |
| memory-pressure | pass, 8 checks | fake `MemAvailable=100000 kB` caused monitor abort; owned root removed |
| interruption | pass, 7 checks | SIGTERM handled; cleanup removed root; no test processes remain |
| rollback-sigkill | pass, 9 checks | runner SIGKILL left owned root/test processes; rollback helper removed root, stock unchanged |
| duplicate | pass, 8 checks | second runner refused; first runner remained active and was then interrupted/cleaned |
| keep-rollback | pass, 11 checks | `C3_KEEP_TEST_DIR=1` kept logs; 6 monitor status lines, no failure; rollback removed kept root |

Across all scenarios: sentinel files (`/mnt/UDISK/sentinel-outside.txt`, `/mnt/UDISK/pre-existing-dir/keep.txt`, and the pre-existing test-root sentinel) and mock stock services remained unchanged; no test process remained after cleanup. Logs: `artifacts/phase0c4/rehearsal/results/*.log`.

## 4. Read-only device readiness (no writes)

Read-only SSH queries only; no runtime bundle, scripts or test directory were copied.

| Item | Observed |
|---|---|
| RAM | 2,030,720 KiB total; 728,144 KiB free; **1,433,368 KiB MemAvailable**; swap 0 |
| UDISK | 5,993,772 KiB filesystem; 36,832 KiB used; **5,940,556 KiB available** |
| Overlay | 267,554 KiB available |
| `/rom` | 425,472 KiB; 100% used |
| Memory PSI | `/proc/pressure/memory` absent (Linux 4.9); only the MemAvailable fallback is applicable |
| UUID | available |
| Stock Moonraker | 4 PIDs; 4 Moonraker listeners on 7125–7128; all four `/server/info` HTTP 200 |
| Stock Klipper | 1 `klippy.py` PID; 1 `klipper_mcu` PID; 1 `/tmp/klippy_uds` socket |
| Stock Klipper states | 7125: connected=true, state=error; 7126–7128: disconnected (pre-existing degraded state) |
| Test staging | `/mnt/UDISK/c3-physical`, its bundle and `/mnt/UDISK/.c3-physical-test` are not present |

**Threshold realism:** preflight 768 MiB memory leaves ~632 MiB below the observed 1.37 GiB MemAvailable; preflight 1 GiB UDISK leaves ~4.66 GiB below the observed 5.67 GiB free. Monitor abort limits of 512 MiB memory/disk and 128 MiB test-directory growth leave margin for the approximately 233 MiB extracted runtime. These thresholds are realistic for the observed device.

**Important service-health observation:** stock Klipper is already degraded/not ready. The corrected runner snapshots and monitors that baseline but does not require stock Klipper to become ready, because doing so would require changing pre-existing stock state. Independent review should explicitly accept or reject physical execution with that degraded baseline. Phase 0C-4 did not restart or modify stock services.

## 5. Exact physical execution scope requested for approval

No physical execution was performed. The only physical scope proposed is documented in [PHYSICAL_TEST_PLAN.md](PHYSICAL_TEST_PLAN.md) §10:

- stage the fixed bundle with the exact required SHA-256 and the corrected scripts;
- run the read-only preflight;
- run the isolated simulator runtime on `127.0.0.1:17125` for a reviewed duration (default 300 s), with no G-code;
- monitor stock services and sentinel paths every five seconds and abort on any required-condition failure;
- leave stock init scripts, `/usr`, `/overlay`, `/rom`, `/mnt/UDISK/printer_config*` and physical printer hardware untouched;
- remove the owned test root automatically, or collect logs and invoke the rollback helper after interruption.

No firmware write, flash, reboot, stock service restart, package installation, physical CAN/printer access or USB installation is authorized by this report.

## 6. Remaining decisions / blockers before physical execution

1. Independent review must approve the exact fixed bundle/scripts (this report and the updated plan) and the physical test window.
2. The pre-existing degraded stock Klipper baseline must be accepted or addressed before physical execution.
3. The fixed bundle and scripts are not staged on the device; staging is a later, approved write step.
4. A physical rehearsal on the target is still required to confirm device glibc 2.23/kernel 4.9.191 behavior, actual memory/disk margins and stock service baseline detection with the real BusyBox/tools.
5. Linux 4.9 has no PSI memory file; the documented MemAvailable fallback remains the memory-pressure signal.
6. Phase 0C-1 USB/firmware deployment gates remain closed.

## 7. Evidence

- [PHYSICAL_TEST_PLAN.md](PHYSICAL_TEST_PLAN.md)
- [device-readiness-summary.json](../artifacts/phase0c4/device-readiness-summary.json)
- [rehearsal summary](../artifacts/phase0c4/rehearsal/results/summary.json) and per-scenario logs under `artifacts/phase0c4/rehearsal/results/`
- Corrected scripts: [c3_physical_lib.sh](../tools/c3_physical_lib.sh), [c3_physical_preflight.sh](../tools/c3_physical_preflight.sh), [c3_physical_run.sh](../tools/c3_physical_run.sh), [c3_physical_rollback.sh](../tools/c3_physical_rollback.sh), [c3_physical_monitor.py](../tools/c3_physical_monitor.py)
- Rehearsal driver: [c3_phase0c4_rehearsal.py](../tools/c3_phase0c4_rehearsal.py)
- Corrected preservation branch: `phase0c3-hardening`; the final corrected commit and branch URL are reported in the Phase 0C-4 delivery response (the branch tip includes this report).
