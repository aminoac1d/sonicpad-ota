# Phase 3E — RC3 final physical acceptance and recovery procedure

This is an **offline-prepared procedure**, not a record of physical execution.
No SonicPad, printer MCU, USB drive, FLSH tool or bootloader was touched in
Phase 3E. The reference device remains untouched. Complete Phase 3E gates
before any write; stop immediately on any failed gate.

## 1. RC3 artifacts and preconditions

Primary RC3 candidate (full vendor descriptor, same A/B + U-Boot write as
official 54.20 / RC2):

| Artifact | Bytes | SHA-256 / MD5 |
|---|---:|---|
| `t800-sonic_lcd-ab_1.0.6.54.23.swu` (full) | 501,998,080 | SHA-256 `a9ee8d75607894d5196153f157a2927f95b28561e89f8934bc57f2d2b35bcf9a`; MD5 `23e5c2f0668c9831eaa0aedff39bf347` |
| `config.ini` (full) | 195 | SHA-256 `e69545a5e15a70af5178e4e2b9d58cc4c88edaab83dd656dfdaec3c08088eac8`; metadata version `20261223195224`, `type=whole_machine`, `file=t800-sonic_lcd-ab_1.0.6.54.23.swu`, `hash=23e5c2f0668c9831eaa0aedff39bf347` |
| `rootfs-rc3.sqsh` | 490,008,576 | SHA-256 `97ca05241e80c1f6cbfeaee83ba2faac53eb67011abbd3c0db9c1ac0487a5545`; 44.69 MiB headroom under 512 MiB |
| `release-rc3.tar.gz` | 103,282,030 | SHA-256 `20cac245c789ebbd3422cf62a108f9107c1bb486f28d654869525f5f1f80741c` |

The full RC3 SWU keeps the official 54.20 kernel (`f2c44754…54f9`), U-Boot
image (`75cafea0…4b8e`) and A/B bootenv blocks. Stock `swupdate v2019.11.0
--check` reports `successfully checked`; `config.ini` is generated and
round-tripped through the stock Creality plugin. See
[rc3-swu-manifest.json](../artifacts/phase3e/rc3-swu-manifest.json).

**Optional evaluated minimal-write candidate (not the default first-acceptance
artifact):** `t800-sonic_lcd-ab_1.0.6.54.23.swu` in `swu-rc3-minimal/` (SHA-256
`39af26b8443ed158b16a0b35001053e39172dfa841d77f4a6970423a99ebe673`, MD5
`c72c80344add56fd1837bf6d9732e2fe`, config.ini SHA-256
`4c10d2e5448796fd9edd8ddde63ee5c09302ada5b939302831d51485b9df71a5`) omits
the `awuboot` image only; stock `swupdate --check` passes and the kernel/rootfs
and all bootenv entries are retained. It is **CONDITIONAL** and has no physical
validation yet; use it only after separate owner approval and only from the
verified official 54.20 stock slot. Do not use it if the existing bootloader
is not the known-good official 54.20. See
[PHASE3E_SWU_MINIMAL_WRITE.md](PHASE3E_SWU_MINIMAL_WRITE.md).

The official 54.20 SWU / 43.51 PhoenixSuit resources and the separate encrypted
backup key remain unchanged prerequisites. Confirm exactly one `.swu` and its
matching `config.ini` at USB root; never mix full and minimal pairs.

## 2. Before any write — verify artifacts and recovery net

1. Verify the full RC3 SWU and `config.ini` hashes above. Decrypt `config.ini`
   with the stock `plugins.secret.Encrypt().decrypt_oralce` and require exact
   metadata match (new version `1.0.6.54.23`, `whole_machine`, exact SWU
   filename and MD5). Run stock `swupdate -c -i` on the USB candidate and
   require `successfully checked`.
2. Preserve/verify raw backups of both boot/rootfs slots, env/env-redund,
   UDISK and overlay (the existing Phase 1 vault is referenced, never
   overwritten). Accept that the custom V1.11.04 rootfs is not restorable via
   an official Creality tool.
3. Verify the recovery net on the actual device: enter FEL mode using the
   documented button + CAM USB-A cable; confirm the Windows host/driver sees
   the Allwinner device and PhoenixSuit is ready (do **not** burn yet);
   confirm UART/U-Boot console access or explicitly accept FEL-only recovery.
   If neither console nor FEL can be confirmed, stop.
4. Confirm the booted custom UI presents the stock USB update prompt for the
   **official 54.20** package (cancel before confirming). If it does not,
   stop.
5. Record `fw_printenv` (`boot_partition`, `root_partition`, `swu_version`,
   `swu_mode`/`swu_software`/`swu_param`/`swu_next` empty), `/proc/cmdline`,
   eMMC health, pstore, stable power (UPS/AC), maintenance window, and no
   active print (`print_stats.state` standby/complete and Klipper ready on all
   configured instances). Confirm UDISK has ≥1 GiB free. Confirm no updater is
   active.
6. If UART/U-Boot console is available, record current U-Boot version/build
   and env (`boot_partition=bootA`, `root_partition=rootfsA`, both current
   custom slots). Do not alter bootloader code.

## 3. Establish a known-good official 54.20 stock slot first

7. Booted in custom A, install **official 54.20** through the stock UI so slot
   B gets official stock (writes B; A stays custom). Do not interrupt or
   remove USB. After reboot require `boot_partition=bootB`,
   `root_partition=rootfsB`, `swu_version=1.0.6.54.20`, cmdline root
   `/dev/mmcblk0p8`, stock UI working.
8. If B does not boot, stop and recover with the verified U-Boot console
   (`boot_partition=bootA`, `root_partition=rootfsA`, saveenv, reset) or FEL.
   Do not retry until the failure is understood.
9. Freeze B as the stock known-good fallback. Do not run a stock UI update
   while booted from A afterwards (it would overwrite B). Confirm the official
   54.20 U-Boot baseline is now the one in use before considering the optional
   minimal-write candidate.

## 4. Install RC3 from the stock slot

10. Booted in stock B, apply the **full RC3** USB pair through the stock UI
    (default first acceptance). It writes A (`boot_partition=bootA`,
    `root_partition=rootfsA`, `swu_version=1.0.6.54.23`, unchanged direction
    `now_B_next_A`). Never interrupt, especially while U-Boot is being
    written. Do not overwrite B.
11. After reboot require cmdline root `/dev/mmcblk0p7`, expected
    `fw_printenv` values (`bootA`, `rootfsA`, `1.0.6.54.23`, no pending
    `swu_*`), `/usr/share/sonicpad-runtime/sonicpad-release-rc3.tar.gz.sha256`
    matches the release archive, `sonicpad-runtime` ready marker exists,
    `sonicpad-release status` current `rc3`, and health state has no pending
    trial or unresolved error. Keep B untouched.
12. If separately approved to use the optional minimal-write candidate instead
    of full RC3: require step 9's official 54.20 U-Boot verification before
    writing, use only the matching minimal `config.ini`, and treat failure to
    apply `boot_partition`/`root_partition` (or an unexpected U-Boot write
    log) as a hard stop. There is no physical evidence yet for this variant;
    the full vendor-descriptor SWU is the safe fallback.

## 5. RC3 read-only acceptance checks

- `/etc/sonicpad-release` shows `rootfs=1.0.6.54.23-rc3`, `runtime=rc3`,
  `base=1.0.6.54.20`.
- `/mnt/UDISK/sonicpad/current` → `releases/rc3`; `state/runtime-ready`
  exists; `state/runtime_boot.log` has no error. The RC3 release `.phase3.json`
  has schema `sonicpad-phase3e-full/1` and full-tree manifest
  (8,187 regular files / 1,049 symlinks / 746 dirs / 273,976,449 bytes in the
  lab staging check); `sonicpad-release verify` passes.
- All configured printer slots are idle/ready via `printer_state` /
  `service_control`; Moonraker is v0.11.0 and Klipper v0.14.0+c9559fa. Physical
  procd PID-1 startup/respawn/shutdown remains the gate described in Phase 3D.
- Original Qt/WebEngine UI loads FirmwareTools, printer selection, files,
  settings, language switching; logs have no CORS/WebSocket errors from the
  normal on-device path.
- **Original FirmwareTools Generate → Export** (real hardware): verify the
  original vendor frontend click produces `compileConfig` and the real local
  builder request, reaches the export dialog within the frontend's polling
  window, exports to the real USB root, and the exported hash equals the
  builder manifest. The RC3 lab demonstrated this with the compatible x86
  shell and real builder/backend (36,444 B, SHA-256
  `7e3fbd74…f9c`; QEMU build took 225.7 s so the lab made one extra original
  `searchResult()` poll after the built-in ~210 s window; on physical hardware
  the measured build was ~66 s, well inside the window). A successful physical
  click-through of the vendor `qt-browser` remains required.
- **Builder access control:** on-device `127.0.0.1` requests to
  `/settings/printer/bin/` and `/api/feedback/update_klipper_bin` work; a
  request from a LAN client is denied with 403 by nginx. Do not weaken this to
  make a remote browser generate firmware; use Firmware Tools on the device.
- **Permissions:** `/mnt/UDISK/sonicpad`, `printer_config*`, `printer_logs*`,
  `.crealityprint/{upload,video,snapshot}`, `.sonicpad_moonraker/slot*/database`
  are root-owned `0755` (not world-writable). `/mnt/UDISK` itself remains the
  stock `1777` mount point. Record `stat` evidence; all vendor services run as
  root. If a vendor function writes as a non-root account on real hardware,
  stop and report before weakening modes.
- **Legacy MCU quarantine:** `/usr/share/klipper-brain/printer_config/firmware`
  is absent; 32 assets with manifest are under `legacy-mcu-quarantine/firmware`.
  BootGuide model list, config install and FirmwareTools Generate/Export are
  verified in the lab. **The legacy BootGuide prebuilt-firmware copy and
  line-write branches are intentionally unsupported** (40 card models silently
  fail to copy because sources are gone; 10 line models lack input files).
  Never use BootGuide firmware update/copy on RC3; use Firmware Tools Generate
  → Export. Test at least model selection + config install and document the
  quarantine notice. See [PHASE3E_QUARANTINE_IMPACT.md](PHASE3E_QUARANTINE_IMPACT.md).
- **Migration:** `state/config-migration.json` and
  `state/legacy-db-migration.json` report success or explicit reasons.
  `moonraker.conf.pre-rc2.bak` is byte-identical to the pre-migration file;
  the real user `[update_manager moonraker]`/`[update_manager klipper]`
  settings remain; only invalid `[update_manager client ...]` sections are
  disabled. The preserved real stock SQLite database from
  `/root/printer_data/database/moonraker-sql.db` is copied into slot1
  `database/moonraker-sql.db` when no target exists; verify integrity and
  that the original stock file is unchanged. Do not expect real LMDB migration
  on this device snapshot (none exists).
- **Routing proxy:** `/__sonicpad_health` reports `workers` and `queue`;
  watch proxy RSS over the acceptance window. RC3 uses a fixed 8-worker pool
  (not thread-per-request); the target-runtime benchmark gave flat RSS
  (58.0 MB across the 24-sample final-image lab and 47.7 MB plateau over 3000
  synthetic requests, versus +63 MB over 1500 requests on RC2).
- **Stability timeout:** the single RC2 3 s client timeout was correlated with
  WSL2 memory pressure/page-allocation stalls, not a persistent Moonraker
  failure. Run the physical acceptance on a quiet device and record any
  timeout with its raw sample; do not treat one 3 s client timeout as proof of
  a Moonraker defect. See [PHASE3E_MOONRAKER_TIMEOUT.md](PHASE3E_MOONRAKER_TIMEOUT.md).

## 6. Stop conditions (hard)

- Any artifact hash/decryption mismatch, a mixed full/minimal SWU+config.ini
  pair, missing official recovery image, or unverified USB contents.
- FEL not confirmed and no verified UART/U-Boot console with owner acceptance.
- Booted custom UI does not present the official 54.20 update prompt.
- `boot_partition`/`root_partition` inconsistent with the running slot, any
  pending `swu_*` state, active updater, eMMC I/O errors, pstore panic,
  unstable power, insufficient UDISK free space, or insufficient window.
- Any active print/pause or unreachable printer instance when a service
  restart or runtime update is proposed. **Never use `--force` to restart a
  confirmed printing/paused instance.**
- New slot boot failure, repeated boot loop/update recursion, U-Boot write
  interruption, unexpected bootloader write when the minimal candidate was
  selected, or env not committed after a minimal-write update: stop, power off
  if needed, recover to the known-good stock slot.
- Any plan to overwrite the stock fallback slot; do not create a new SWU while
  booted from the slot whose fallback must be preserved without explicit
  reviewed direction.
- Any BootGuide firmware copy/line-write attempt, any LAN caller reaching the
  builder routes, or any world-writable data directory reappearing.

## 7. Recovery branches

- **RC3 A won't boot:** switch to B with the verified U-Boot console/env or
  FEL. Once B boots, re-apply a verified full RC3 SWU to A only.
- **A boots but runtime unhealthy:** check `sonicpad-release status` and
  `state/health.json`; let the trial roll back or run
  `sonicpad-release rollback`. If the first seed has no previous runtime, fall
  back to firmware slot B or deliver a new firmware; do not corrupt data
  partitions.
- **Interrupted SWU with pending env:** from console or a booted shell inspect
  and clear `swu_mode`, `swu_software`, `swu_param`, `swu_next` before retry.
- **Both slots unbootable:** FEL/PhoenixSuit to official 43.51 (documented, not
  physically proven here); rebuild state by official USB updates. Raw custom
  image restore is unsupported.
- **Minimal-write variant leaves boot/root env unchanged or fails to reboot:**
  do not retry blindly; recover to the preserved stock B, record `fw_printenv`,
  and use the full vendor-descriptor RC3 SWU for the next attempt.

## 8. Explicit physical non-goals

Do not flash a printer MCU, move axes/heat/nozzle, write a physical USB, or
modify U-Boot code during the RC3 smoke acceptance unless separately approved.
Do not use BootGuide legacy firmware copy/line-write on RC3. No public release
is authorised by this document.
