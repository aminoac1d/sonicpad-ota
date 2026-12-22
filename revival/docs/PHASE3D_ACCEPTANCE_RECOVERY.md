# Phase 3D — firmware recovery investigation and RC2 physical acceptance

This document is an **offline plan**, not a record of physical execution. No
SonicPad, printer MCU, USB drive, FLSH tool or bootloader was touched in Phase
3D. The reference device remains untouched.

## 1. Vendor boot architecture (observed in official 1.0.6.54.20)

| Layer | Observation |
|---|---|
| Slots | `bootA`/`bootB` = `mmcblk0p5`/`p6` (15 MiB); `rootfsA`/`rootfsB` = `p7`/`p8` (512 MiB). Active A on the captured device; both slots held the same custom V1.11.04 image, so there is **no stock fallback slot**. |
| Selection | U-Boot bootcmd reads `${boot_partition}`; active rootfs kernel cmdline is `root=/dev/mmcblk0p7`. `systemAB_next` is informational only in the verified boot path. |
| SWU | Stock `sw-description` writes the inactive slot, flashes U-Boot (`awuboot`) and sets `boot_partition`, `root_partition`, `systemAB_next`, `swu_version`, `swu_next=reboot`. RC2 keeps this exact vendor descriptor, adding only a new version string; kernel and U-Boot blobs are byte-identical to official 54.20. |
| Fallback | **None automatic.** No `bootcount`/`bootlimit`/`altbootcmd` fallback exists; a bad new slot will not auto-revert. |
| Trust | Vendor `swupdate` is not signed-image/hash-verification configured. SWU and config.ini must be treated as trusted inputs. |
| Recovery | Factory reset (`recovery.sh all`) wipes UDISK/overlay, **not** `/rom` or boot slots. Unbootable-device recovery is FEL + PhoenixSuit with official 43.51 (documented by vendor; not physically proven here and not verified on Linux). |
| Deployment | RC2 remains an official 54.20 A/B SWU; it rewrites the inactive slot's rootfs and (unchanged) U-Boot image. It is not a bootloader modification, but it is also not a no-U-Boot single-slot updater. A future safer variant could omit the `uboot` image and restrict the descriptor to one direction (audited, **not built** in RC2). |

### Runtime rollback vs firmware boot recovery

| Layer | What it recovers | What it cannot recover |
|---|---|---|
| RC2 runtime release pointer/trial (`sonicpad-release`, health supervisor) | Bad or partial runtime release on UDISK, interrupted pointer update (`.phase3-pending`), unusable new trial when printers are idle | A kernel/SquashFS/init that does not boot; boot slot selection; U-Boot failure; UDISK loss beyond reseeding from `/rom` |
| Firmware A/B / stock SWU | Rootfs/kernel of the inactive slot from a **booted** working slot; manual slot switch via U-Boot console/env; FEL for unbootable device | Automatic fallback (not present); transparent recovery if the active slot's init never starts |

The first RC2 seed has no previous runtime release, so runtime rollback does not
apply until a later runtime version is activated.

## 2. Offline changes affecting physical recovery

- `runtime_boot.sh` now refuses to write when `/mnt/UDISK` is not a separate
  mountpoint, is not writable, or has less than 450,000 KiB free. It waits up to
  30 s for the mount and retries seed/verify up to 3 times. A missing mount
  cannot be seeded into the rootfs.
- Klipper/Moonraker/health/seed-gated services wait up to 60 s for
  `state/runtime-ready` and fail visibly otherwise.
- `legacy_moonraker_migration.py` preserves original
  `/mnt/UDISK/.moonraker_database*` folders and copies to per-slot SQLite.
- RC2 rootfs includes the legacy MCU binaries **inside the rootfs under
  `legacy-mcu-quarantine`**; the stock UI cannot distribute them as current
  firmware. They are not deleted.
- All runtime release state remains on UDISK, which factory reset wipes; a
  factory reset safely re-seeds from the signed-by-location `/rom` seed.

## 3. Physical acceptance gates for the single reference device

These gates are deliberately strict. **Stop immediately** when any gate fails
until the device is recovered and the failure understood.

### 3.1 Before any write — verify artifacts and recovery net

1. Verify the RC2 SWU/config.ini hashes below and that `config.ini` decrypts
   with the stock `plugins.secret.Encrypt().decrypt_oralce` to the expected
   JSON (`whole_machine`, SHA-256/MD5 of SWU, new version 1.0.6.54.22, exact
   filename). Put exactly one `config.ini` and one `.swu` at USB root; no
   extra firmware files. Verify with stock `swupdate -c -i`.
2. Preserve raw backups of both boot/rootfs slots, env/env-redund, UDISK and
   overlay, with a separate key; accept that the custom V1.11.04 rootfs is not
   restorable through an official Creality tool.
3. Verify the recovery net on the actual device: enter FEL mode using the
   documented button + CAM USB-A cable, confirm the Windows host/driver sees
   the Allwinner device and PhoenixSuit is ready (do **not** burn yet), and
   confirm UART/U-Boot console access or explicitly accept FEL-only recovery.
   If neither console nor FEL can be confirmed, stop.
4. Confirm the booted custom UI presents the stock USB update prompt for the
   **official 54.20** package (cancel before confirming). If it does not, stop.
5. Record `fw_printenv` (`boot_partition`, `root_partition`, `swu_version`,
   `swu_mode`/`swu_software`/`swu_param`/`swu_next` empty), `/proc/cmdline`,
   eMMC health, pstore, stable power (UPS/AC), maintenance window and no
   active print (`print_stats.state` standby/complete and Klipper ready on all
   configured instances). Confirm UDISK has ample free space (≥1 GiB).
   Confirm no updater is active.

### 3.2 Establish a known-good stock slot first

6. Booted in custom A, install **official 54.20** through the stock UI so slot
   B gets official stock (writes B; A stays custom). Do not interrupt or remove
   USB. After reboot require `boot_partition=bootB`, `root_partition=rootfsB`,
   `swu_version=1.0.6.54.20`, cmdline root `/dev/mmcblk0p8`, stock UI working.
7. If B does not boot, stop and recover with the verified U-Boot console
   (`boot_partition=bootA`, `root_partition=rootfsA`, saveenv, reset) or FEL.
   Do not retry the update until the failure is understood.
8. Freeze B as the stock known-good fallback. Do not run a stock UI update while
   booted from A afterwards (it would overwrite B).

### 3.3 Install RC2 from the stock slot

9. Booted in stock B, apply the RC2 USB pair through the stock UI. It writes A
   (`boot_partition=bootA`, `root_partition=rootfsA`, `swu_version=1.0.6.54.22`
   from the unchanged descriptor direction now_B_next_A). Never interrupt,
   especially while U-Boot is being written.
10. After reboot require cmdline root `/dev/mmcblk0p7`, the expected
    `fw_printenv` values, no pending `swu_*`, `sonicpad-runtime` ready marker,
    `sonicpad-release status` current `rc2`, and health state with no pending
    trial/unresolved error. Keep B untouched.

### 3.4 RC2 acceptance checks (read-only first)

- `/etc/sonicpad-release` shows `rootfs=1.0.6.54.22-rc2`, runtime `rc2`.
- `/mnt/UDISK/sonicpad/current` → `releases/rc2`, `state/runtime-ready`
  exists, `state/runtime_boot.log` has no error.
- `sonicpad-release status`, `printer_state.check` / service verification for
  all configured instances; all idle, Klipper ready, Moonraker versions v0.11.0.
- Original Qt/WebEngine UI loads FirmwareTools, printer selection, files,
  settings, language switching; logs have no CORS/WebSocket errors.
- Legacy MCU binaries are present only under `legacy-mcu-quarantine`; stock
  model selection still installs configs, but Generate/Export uses the local
  v0.14 builder output only.
- `legacy-db-migration.json`/`state/config-migration.json` report success or
  explicit reasons; LMDB originals sha256 unchanged.

### 3.5 Stop conditions (hard)

- Any artifact hash/decryption mismatch, missing official recovery image, or
  unverified USB contents.
- FEL not confirmed and no verified UART/U-Boot console with owner acceptance.
- Booted custom UI does not present the official update prompt.
- `boot_partition`/`root_partition` inconsistent with the running slot, any
  pending `swu_*` state, active updater, eMMC I/O errors, pstore panic, unstable
  power, insufficient UDISK space, or insufficient window.
- Any active print/pause or unreachable printer instance when a service restart
  or runtime update is proposed. **Never use `--force` to restart a confirmed
  printing/paused instance.**
- New slot boot failure, repeated boot loop/update recursion, or U-Boot write
  interruption: stop, power off if needed, recover to the known-good slot.
- Any plan to overwrite the stock fallback slot; do not create a new SWU while
  booted from the slot whose fallback must be preserved without an explicit
  reviewed direction.

### 3.6 Recovery branches

- **RC2 A won't boot:** switch to B with the verified U-Boot console/env or FEL.
  Once B boots, re-apply a verified RC2 SWU to A only.
- **A boots but runtime unhealthy:** check `sonicpad-release status` and
  `state/health.json`; let the trial roll back or run
  `sonicpad-release rollback`. If first seed has no previous runtime, fall back
  to firmware slot B or deliver a new firmware; do not corrupt data partitions.
- **Interrupted SWU with pending env:** from console or a booted shell inspect
  and clear `swu_mode`, `swu_software`, `swu_param`, `swu_next` before retry.
- **Both slots unbootable:** FEL/PhoenixSuit to official 43.51 (documented, not
  physically proven here); rebuild state by official USB updates. Raw custom
  image restore is unsupported.

## 4. Artifact prerequisites (RC2)

The final RC2 hashes are recorded in `PHASE3D_RC2.md` and
`artifacts/phase3d/rc2-swu-manifest.json`. Confirm them on the prepared USB
before the window. The official 54.20 SWU and official 43.51 FEL image remain
unchanged prerequisites.

## 5. Explicit physical non-goals

Do not flash a printer MCU, move axes/heat/nozzle, write a physical USB, or
modify U-Boot code during the RC2 smoke acceptance unless separately approved.
No public release is authorised by this document.
