# SonicPad Revival — Phase 0C-3 Physical Test Plan

**Status: PREPARED ONLY — NOT EXECUTED.**  
**Date:** 2026-12-19  
**Constraints:** no device writes, flashing, restarts, package installation, printer commands or hardware experiments were performed in this phase. This plan is for a later, explicitly approved physical-test window. It does not authorize firmware deployment.

## 1. Objective

Validate the Candidate A modern runtime on the actual SonicPad (allwinner R818, Linux 4.9.191, glibc 2.23) as a **reversible, isolated, localhost-only** test while preserving every stock service and configuration. The test uses only the Klipper host-simulator dictionary and a simulated printer configuration; it must not access the physical printer MCU, heaters, sensors, motors, serial ports, CAN bus, GPIO or display hardware.

## 2. Prepared materials

| Item | Location | Status |
|---|---|---|
| Read-only preflight check | [tools/c3_physical_preflight.sh](../tools/c3_physical_preflight.sh) | prepared, not run |
| Reversible test runner | [tools/c3_physical_run.sh](../tools/c3_physical_run.sh) | prepared, not run |
| Manual rollback helper | [tools/c3_physical_rollback.sh](../tools/c3_physical_rollback.sh) | prepared, not run |
| Runtime bundle | to be copied by operator as `/mnt/UDISK/c3-physical/runtime.tar.gz` | offline artifact |
| Runtime config/scripts | generated inside the test directory by the runner | never placed in stock config paths |
| Test ports | `127.0.0.1:17125` (optionally 17125–17128) | isolated from stock 7125–7128 |

The physical test plan and scripts are **not** present on the device in Phase 0C-3. The operator must explicitly transfer and run them only after approval.

## 3. Safety design

1. **No stock writes:** the runner writes only under `/mnt/UDISK/.c3-physical-test` and never writes `/etc`, `/usr`, `/overlay`, `/rom`, `/mnt/UDISK/printer_config*`, `/mnt/UDISK/printer_logs*`, or `/mnt/UDISK/.crealityprint`.
2. **No stock service changes:** stock Klipper/Moonraker services are neither stopped nor restarted. Stock init scripts are not modified. Stock ports 7125–7128 remain available to stock services.
3. **Isolated localhost:** Moonraker binds `127.0.0.1:17125` only. Klipper API uses a Unix socket inside the test directory. No LAN exposure is requested; access is through an operator SSH forward if needed.
4. **No physical printer endpoint:** generated config names no `/dev/tty*`, `/dev/serial*`, `/dev/mmcblk*`, `/dev/gpio*`, `/dev/can*` or `by-id` path. Klipper is started with `-d` host-simulator dictionary debug mode and a deliberately absent simulated MCU path; no serial/CAN driver is opened. The runner refuses if the generated config matches a physical-device pattern.
5. **No root-home side effects:** `HOME`, `TMPDIR` and `XDG_CACHE_HOME` are redirected under the test directory; bytecode generation is disabled.
6. **Explicit confirmation gates:** the runner refuses without `C3_PHYSICAL_TEST_CONFIRM=YES`; rollback refuses without `C3_CONFIRM_ROLLBACK=YES`.
7. **Preflight fail-closed thresholds:** root, UDISK mounted, MemAvailable ≥ 512 MiB (524,288 KiB), UDISK free ≥ 1 GiB (1,048,576 KiB), bundle present and optionally SHA-256 matched, isolated ports 17125–17128 free, no active previous test marker, no `swupdate` process.
8. **Process isolation:** PID files plus command-line verification against the test root are used for cleanup. The runner never uses stock service names or a broad `pkill` against production processes. The manual rollback likewise checks `/proc/<pid>/cmdline` before killing.
9. **Automatic cleanup:** an EXIT/INT/TERM trap stops the test processes and removes the test root by default. `C3_KEEP_TEST_DIR=1` preserves logs for operator collection; the manual rollback can then remove them.
10. **No hardware experiment:** no serial console commands, GPIO toggling, motor homing, temperature changes, fan commands to physical hardware, or network/Wi-Fi changes.

## 4. Expected operator procedure (future, after approval)

### 4.1 Transfer (only in the approved window)

The phase 0C-3 work did **not** perform these steps. An operator would:

- verify the runtime bundle SHA-256 against the published artifact;
- copy the sanitized runtime bundle, selftest reports, and these scripts to an isolated directory such as `/mnt/UDISK/c3-physical/`;
- keep the bundle outside stock data paths and never overwrite stock paths.

### 4.2 Preflight (read-only)

```sh
C3_BUNDLE=/mnt/UDISK/c3-physical/runtime.tar.gz \
C3_BUNDLE_SHA256=<published sha256> \
C3_TEST_ROOT=/mnt/UDISK/.c3-physical-test \
C3_PORT=17125 \
sh /mnt/UDISK/c3-physical/c3_physical_preflight.sh
```

The preflight prints stock service PIDs for the operator record and exits nonzero on any failed condition. It does not write to disk.

### 4.3 Reversible runtime test

After reviewing the preflight output and confirming the approval scope:

```sh
C3_PHYSICAL_TEST_CONFIRM=YES \
C3_BUNDLE=/mnt/UDISK/c3-physical/runtime.tar.gz \
C3_BUNDLE_SHA256=<published sha256> \
C3_TEST_ROOT=/mnt/UDISK/.c3-physical-test \
C3_PORT=17125 \
C3_DURATION=600 \
C3_KEEP_TEST_DIR=0 \
sh /mnt/UDISK/c3-physical/c3_physical_run.sh
```

The runner:

- creates the test root; verifies mem/disk/port conditions and bundle hash;
- extracts the runtime bundle into the test root;
- writes test-only `printer.cfg` and `moonraker.conf` inside the test root;
- starts the test Klipper with the host-simulator dictionary and test Moonraker on `127.0.0.1:17125`;
- waits for `klippy_connected=true`, `klippy_state=ready`, and `printer.state=ready`;
- sends only simulated dictionary-mode commands (`M114`, `M104`, `M140`, `G4`, etc.) to the test instance;
- keeps the test alive for `C3_DURATION` seconds;
- stops only its own test PIDs and removes the test root (unless `C3_KEEP_TEST_DIR=1`).

The stock frontend/backend are not involved in this physical runtime test; they remain running unmodified. Frontend/backend compatibility with the modern runtime was established offline in Phase 0C-2/0C-3.

### 4.4 Optional SSH access

If an operator needs to query the isolated port from a workstation, use an SSH local forward rather than exposing the port on the LAN, for example:

```sh
ssh -N -L 17125:127.0.0.1:17125 root@<sonicpad>
```

No firewall, nginx, or stock startup configuration change is required or authorized by this plan.

## 5. Automatic cleanup and failure handling

- Normal exit: trap stops test PIDs, removes `ACTIVE`, PID files, and test root (unless kept). It does not stop or restart stock services.
- Startup failure (missing socket/health): the same trap removes test processes; log tails are printed to the console; no stock config was touched.
- Operator interrupt (INT/TERM): trap runs; stock services remain untouched.
- Hard kill/power loss during the test: the test root may remain with an `ACTIVE` marker and PID files. The next preflight refuses; use the manual rollback:

```sh
C3_CONFIRM_ROLLBACK=YES \
C3_TEST_ROOT=/mnt/UDISK/.c3-physical-test \
C3_KEEP_TEST_DIR=0 \
sh /mnt/UDISK/c3-physical/c3_physical_rollback.sh
```

The rollback helper:

1. reads test PID files;
2. kills a PID only if `/proc/<pid>/cmdline` still contains the test root;
3. refuses if any process still references the test root;
4. removes the test root (or keeps it with `C3_KEEP_TEST_DIR=1`);
5. does not touch stock `/etc/init.d`, `/usr`, `/overlay`, `/rom`, or stock printer configuration/log directories.

## 6. Exact rollback instructions (manual verification)

If the helper itself is unavailable, an operator can verify and perform the equivalent:

```sh
# Inspect, do not use broad pkill names.
ps | grep /mnt/UDISK/.c3-physical-test

# For each test PID whose /proc/PID/cmdline references the test root:
for p in $(cat /mnt/UDISK/.c3-physical-test/klipper.pid \
              /mnt/UDISK/.c3-physical-test/moonraker.pid 2>/dev/null); do
  grep -q /mnt/UDISK/.c3-physical-test /proc/$p/cmdline 2>/dev/null && kill $p
done

rm -rf /mnt/UDISK/.c3-physical-test
```

After rollback, verify stock services still run and respond on their normal ports; no reboot is required. Never remove or edit stock printer configs as part of this test.

## 7. Stop conditions

Stop and roll back immediately if any of the following occurs:

- a generated config or process command line references physical printer hardware;
- a stock Moonraker/Klipper PID or stock port is lost;
- MemAvailable drops below the safety threshold or the device reports memory pressure;
- any stock configuration/startup file changes;
- the operator cannot confirm the exact command scope;
- the test touches any physical MCU/CAN/serial/GPIO path.

## 8. What is intentionally not tested

- No real MCU, heater, sensor, motor, serial, CAN, GPIO, display, camera or Wi-Fi hardware.
- No flash, firmware image, recovery execution, partition write or double-boot slot switch.
- No stock frontend/backend change; their compatibility was tested off-device.
- No long-duration reliability claim on the target hardware (the two-hour offline stability run is separate and uses emulation/containers).

## 9. Readiness statement

The physical-test **design and scripts are prepared** and syntax-checked offline. They have **not** been copied to or executed on the SonicPad. A physical test window, approval, exact bundle hash, and operator confirmation are required before execution.
