# Native ARM64 Builder Test Plan — Prepared, Not Executed

**Date:** 2026-12-20  
**Status:** Complete offline preparation and rehearsal. **No physical device write or execution occurred in Phase 2C.** This plan requires separate approval before the commands are run on the real SonicPad.

## 1. Objective

On the real SonicPad, using its own ARM64 CPU and the installed modern runtime, build, validate and export a **local** Ender-3 S1 Plus STM32F401 firmware in a temporary, ownership-marked `/mnt/UDISK` workspace, while measuring time, RAM, CPU, storage and thermal behavior and monitoring stock-service continuity.

**No MCU connection or flashing is required or permitted.** The exported binary goes to a simulated test directory inside the owned workspace, never to the real USB path or printer.

## 2. Safety constraints

- No flasher, `flash_usb.py`, `line_write_printer`, `stop_adb_app`, printer G-code, service restart or reboot command is in the scripts.
- The owned root is created only under `/mnt/UDISK/c6-native-builder-<token>`; the runner refuses a pre-existing root or symlink `/mnt/UDISK`/root.
- `OWNER.json` records the ownership magic, token, PID and start time. Cleanup verifies the marker and removes only that root.
- The runner uses a separate `--root`, `--export` under the root, and simulated test directory; it does not write to `/mnt/exUDISK` or `/mnt/UDISK/.crealityprint/klipper_out` outside the owned root.
- Stock services are snapshotted before and after in strict device mode; failure aborts/records and leaves only the owned root for inspection.
- No network request is made by the builder or runner. Dependencies are staged from the reviewed branch and verified by SHA-256 before extraction.
- No system file under `/usr/bin`, `/usr/share` or vendor startup paths is modified. The staged `cpp`/`g++` shims live inside the staged builder package under the owned root.

## 3. Prerequisites on the device (after approval)

- Booted stock SonicPad UI and stock printer services running; no active print job.
- `/mnt/UDISK` mounted and writable, with at least ~1 GiB free for the temporary workspace and toolchain-independent source extraction.
- The private Python 3.12 runtime already extracted at `/mnt/UDISK/sonicpad-runtime/python/bin/python3.12` (from the regular runtime seed/bootstrap), or the operator stages it under the owned root in the same approved step.
- Vendor ARM/AVR toolchains remain at `/usr/share/gcc-arm-none-eabi` and `/usr/share/avr-gcc`.
- SSH access is provided explicitly by host/user/identity arguments; no device IP, credentials or private keys are stored in the branch.
- A pre-experiment snapshot of `free`, `df`, thermal zones, listener ports 7125–7128, `klippy`/`moonraker`/`klipper_mcu` process presence and `/tmp/klippy_uds*` is captured for the stock-continuity comparison.

## 4. Scripts

Under `revival/tools/phase2c_native_builder/`:

| Script | Role |
|---|---|
| `c6_native_builder_runner.py` | Device-side build/validate/export/metrics/stock-snapshot runner; ownership marker and automatic cleanup |
| `c6_native_builder_cleanup.py` | Idempotent ownership-checked cleanup |
| `c6_native_builder_host.py` | Host-side staging/SSH/SCP orchestrator; `--dry-run` validates and prints the complete plan with no connection |
| `README.md` | Safety summary |

The runner is written for the private Python 3.12 runtime and vendor ARM toolchain. It has an explicit `--rehearsal` mode only for offline verification; that mode marks stock snapshots as `not_applicable` and never contacts the network.

### Host dry-run (no device contact)

```powershell
python revival/tools/phase2c_native_builder/c6_native_builder_host.py `
  --host <approved-host> --user <approved-user> --identity <path-to-approved-key> `
  --token p2c001 --dry-run
```

The dry-run outputs the exact staging tarball, hashes, owned root and SSH/SCP commands. It refuses non-dry-run execution in this phase; physical execution requires a later approved runner/orchestrator revision or explicit approval to enable it.

### Device-side invocation (for the later approved run)

After the approved staging step, the host orchestrator creates the outer owned
staging root `/mnt/UDISK/c6-native-builder-<token>` (and its `OWNER.json`) and
invokes the runner with an inner owned build root. The runner creates that
inner root, builds, prints the result, and cleans it. The outer staging root is
then removed by the ownership-checked cleanup script. A manual invocation has
the same shape:

```sh
/mnt/UDISK/sonicpad-runtime/python/bin/python3.12 \
  /mnt/UDISK/c6-native-builder-<token>/opt/sonicpad-mcu-builder/c6_native_builder_runner.py \
  --token <token> \
  --root /mnt/UDISK/c6-native-builder-<token>/run \
  --builder-package /mnt/UDISK/c6-native-builder-<token>/opt/sonicpad-mcu-builder \
  --config /mnt/UDISK/c6-native-builder-<token>/opt/sonicpad-mcu-builder/configs/stm32f401-64k-usart1.config \
  --source /mnt/UDISK/c6-native-builder-<token>/opt/sonicpad-mcu-builder/mcu_builder/sources/klipper-v0.14.0.tar.gz \
  2>&1 | tee /tmp/c6-native-builder-result.json
```

The runner writes the full JSON result before removing the owned build root
(unless `--keep` is explicitly passed). Capture the stdout/result outside the
root before cleanup. The explicit cleanup script is idempotent and verifies the
outer `OWNER.json`, magic and token before removing the staging root.

## 5. Measurements and pass/fail criteria

The runner records:

- wall time, child user/system CPU time, child max RSS;
- `/proc/meminfo` peak used and minimum available memory;
- `/proc/stat` CPU busy fraction;
- load average, minimum UDISK free space;
- maximum thermal-zone/hwmon temperature;
- stock-service process counts, listener ports 7125–7128 and `klippy_uds*` presence before/after.

Pass criteria for the later physical run:

1. Build succeeds with the pinned source SHA-256 and vendor toolchains; manifest reports the Ender-3 S1 Plus board-profile match, structural validity and effective-config validity.
2. `klipper.bin` exists, is 36,444 B (± the documented small LTO variation), and its manifest/ELF/export SHA-256 values match exactly.
3. `actual_hardware_validated` remains false; no MCU connection or flash is made.
4. Stock service counts/ports/UDS are unchanged and healthy after the build; no service restarted.
5. Owned root is removed by the runner or verified cleanup; no unowned files remain.
6. Timing/RAM/thermal values are recorded and compared with the Phase 2C QEMU baseline (F401 target-equivalent ~220–252 s; real hardware expected to be faster). Any thermal throttle or memory pressure is reported, not suppressed.

## 6. Offline rehearsal already completed

A complete rehearsal was run in the disposable combined-rootfs chroot (target-equivalent ARM64, QEMU) with private Python 3.12, vendor GCC 6.3.1, the same staged package/source/config and the simulation `--rehearsal` mode:

- build succeeded in **231.9 s**, `klipper.bin` **36,444 B**, SHA-256 `bf5db2dd96c99cfed90dbd07a10c3e67cebead9f852bb6f516a50f21f2ce286b`;
- manifest and simulated export hash matched;
- board-profile match was true, structural/effective config valid, actual hardware validation false;
- ownership marker was created, cleanup removed only the owned root, and the runner printed `NATIVE_BUILDER_OK` / `NATIVE_BUILDER_CLEANED`;
- stock checks were correctly marked `not_applicable` for rehearsal.

A second rehearsal with `/proc` and `/sys` available to the chroot adds
resource-sampling metrics: wall **213.6 s**, 252.6 s child user CPU, 14.98 s
child system CPU, 107,040 KiB max child RSS, 107 samples, no sample errors.
Those memory/load/disk figures are host/QEMU rehearsal values, not SonicPad
measurements; thermal was unavailable in the WSL host. They are stored
alongside the rehearsal log. The physical run will record real device values.

## 7. Evidence and stop condition

Evidence is under `revival/artifacts/phase2c/native-builder-rehearsal/`. Phase 2C stops after offline implementation, verification and native physical experiment preparation. No physical device writes, execution, flashing, printer commands, reboots or persistent installations were performed.
