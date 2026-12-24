# Phase 3F — RC4 physical acceptance and recovery procedure

This is an **offline-prepared procedure**, not a record of physical execution.
No SonicPad, printer MCU, USB drive, FEL tool or bootloader was touched in
Phase 3F. The reference device remains untouched. Complete every gate before
any write; stop immediately on any failed gate or unexpected result.

> **Post-execution update (2026-12-24):** The direct full RC4 A-to-B
> installation was subsequently executed after reassessment and owner approval,
> with slot A raw partitions preserved. The first RC4 boot exposed a startup
> wait race and a Moonraker health-path mismatch; both were hotfixed
> persistently on slot B without another SWU flash, plus a shared-overlay
> guard preserving legacy slot A init behavior. The repaired slot B passed a
> final owner-approved clean reboot with all services auto-starting and
> `health.json` `healthy:true`. No printer MCU was flashed. See
> [PHASE3F_RC4_POSTBOOT_HOTFIX_REPORT.md](PHASE3F_RC4_POSTBOOT_HOTFIX_REPORT.md)
> and
> [rc4-postboot-hotfix-validation.json](../artifacts/phase3f/rc4-postboot-hotfix-validation.json).
> A next reproducible USB release, RC5 / 1.0.6.54.25, contains the permanent
> fixes and was built offline but not flashed. This document remains the
> pre-write acceptance procedure.

## 1. RC4 artifacts and preconditions

Primary RC4 candidate (**full vendor descriptor**, same A/B + U-Boot write path
as official 54.20; default first acceptance):

| Artifact | Bytes | SHA-256 / MD5 |
|---|---:|---|
| `t800-sonic_lcd-ab_1.0.6.54.24.swu` (full) | 502,370,816 | SHA-256 `0254e201fcbe4bdee0a04af15c5fbb3da783ea7404f76d6c9a8355bf4495d716`; MD5 `bfd25b281a9cd8c1f53a92ebb119ad7b` |
| `config.ini` (full) | 195 | SHA-256 `cf8cc222fa075760046f2665b6e39fdabae079ee0e836f62f0195fbb973bdd12`; metadata version `20261224024531`, `type=whole_machine`, `file=t800-sonic_lcd-ab_1.0.6.54.24.swu`, `hash=bfd25b281a9cd8c1f53a92ebb119ad7b` |
| `rootfs-rc4.sqsh` | 490,381,312 | SHA-256 `08dc93d54247194cc46d04753eda579b8138e1d29bcc5e7f7a6c1d280790d615`; 46,489,600 B (44.34 MiB) headroom under 512 MiB |
| `release-rc4.tar.gz` | 103,280,231 | SHA-256 `b466ab9ce58bfdcdcde18b2cdec48c069723150846ce8264660a53d6b968aa97` |

The full RC4 SWU keeps the official 54.20 kernel (`f2c44754…54f9`), U-Boot
image (`75cafea0…4b8e`) and A/B bootenv blocks. Stock `swupdate v2019.11.0
--check` reports `successfully checked`; `config.ini` is generated and
round-tripped through the stock Creality plugin. Evidence:
[rc4-swu-manifest.json](../artifacts/phase3f/rc4-swu-manifest.json),
[rc4-rootfs-manifest.json](../artifacts/phase3f/rc4-rootfs-manifest.json).

**Optional evaluated minimal-write candidate (not the default):**
`t800-sonic_lcd-ab_1.0.6.54.24.swu` in `swu-rc4-minimal/` (SHA-256
`31b9cc4b218dc2802ddb1943ec51f8f64860522fe8c4f744091224108e431732`, MD5
`7911c93a40049d7722d3bf23ee7fcc98`, config.ini SHA-256
`e5f0bdc8126ba4388d2739b0a7cb4bfe0f427163f06c7b911822a4a02321c0bc`) omits
the `awuboot` image only; stock `swupdate --check` passes and kernel/rootfs and
all bootenv entries remain. It is **CONDITIONAL**, not physically validated,
and may be used only after separate owner approval, only from a verified
official 54.20 stock slot, and only if the existing U-Boot is the known-good
official 54.20 image. Do not mix full/minimal pairs; use the full SWU as the
default and fallback. See [PHASE3E_SWU_MINIMAL_WRITE.md](PHASE3E_SWU_MINIMAL_WRITE.md).

Private copies and hashes are under
`H:\Ai projects\SonicPad\artifacts\phase3c\private\rc4\`; no OS image is in
Git. Verify `SHA256SUMS` and the matching manifest before preparing the USB.

## 2. Before any write — verify artifacts and recovery net

1. Verify the full RC4 SWU and `config.ini` hashes above. Decrypt `config.ini`
   with stock `plugins.secret.Encrypt().decrypt_oralce` and require exact
   metadata match (version `1.0.6.54.24`, `whole_machine`, exact SWU filename
   and MD5). Run stock `swupdate -c -i` on the USB candidate and require
   `successfully checked`.
2. Preserve/verify raw backups of both boot/rootfs slots, env/env-redund,
   UDISK and overlay. The existing Phase 1 vault is referenced, never
   overwritten. Accept that the custom V1.11.04 rootfs is not restorable via an
   official Creality tool.
3. Verify the recovery net on the actual device: enter FEL mode using the
   documented button + CAM USB-A cable; confirm the Windows host/driver sees
   the Allwinner device and PhoenixSuit is ready (do **not** burn yet);
   confirm UART/U-Boot console access or explicitly accept FEL-only recovery.
   If neither console nor FEL can be confirmed, stop.
4. Confirm the booted custom UI presents the stock USB update prompt for the
   **official 54.20** package (cancel before confirming). If it does not,
   stop.
5. Record `fw_printenv` (`boot_partition`, `root_partition`, `swu_version`,
   `swu_mode`/`swu_software`/`swu_param`/`swu_next`), `/proc/cmdline`, eMMC
   health, pstore, stable power, maintenance window, and no active print
   (`print_stats.state` standby/complete and Klipper ready on all configured
   instances). Confirm UDISK has ≥1 GiB free. Confirm no updater is active.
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

## 4. Install RC4 from the stock slot

10. Booted in stock B, apply the **full RC4** USB pair through the stock UI.
    It writes A (`boot_partition=bootA`, `root_partition=rootfsA`,
    `swu_version=1.0.6.54.24`, unchanged direction `now_B_next_A`). Never
    interrupt, especially while U-Boot is being written. Do not overwrite B.
11. After reboot require cmdline root `/dev/mmcblk0p7`, expected
    `fw_printenv` values (`bootA`, `rootfsA`, `1.0.6.54.24`, no pending
    `swu_*`), `/usr/share/sonicpad-runtime/sonicpad-release-rc4.tar.gz.sha256`
    matches the release archive, `sonicpad-runtime` ready marker exists,
    `sonicpad-release status` current `rc4`, and health state has no pending
    trial or unresolved error. Keep B untouched.
12. If separately approved to use the optional minimal-write candidate
    instead of full RC4: require step 9's official 54.20 U-Boot verification,
    use only the matching minimal `config.ini`, and treat failure to apply
    `boot_partition`/`root_partition` (or unexpected U-Boot write log) as a
    hard stop. The full vendor-descriptor SWU is the fallback.

## 5. RC4 read-only acceptance checks

- `/etc/sonicpad-release` shows `rootfs=1.0.6.54.24-rc4`,
  `runtime=rc4`, `base=1.0.6.54.20`.
- `/mnt/UDISK/sonicpad/current` → `releases/rc4`; `state/runtime-ready`
  exists; `state/runtime_boot.log` has no error. The full-tree RC4 release
  manifest/schema `sonicpad-phase3e-full/1` and `sonicpad-release verify`
  pass; the offline final-image lab verified all four instances plus
  WebSockets (16 samples, 0 API errors, 64/64 WebSocket checks, proxy RSS
  flat at 65,392,640 B in every sample).
- **BootGuide generated assets (new in RC4):** 32 legacy assets remain in
  `legacy-mcu-quarantine/firmware`; 18 generated files (three of them are
  members of the 2 directory assets)
  are installed under `/usr/share/klipper-brain/printer_config/firmware`, with
  the installed manifest at `/usr/share/klipper-brain/bootguide-manifest.json`
  (SHA-256 `d83b9d0c9501288edfd124c33f27e23fbae9433169af196b2691124e39e1029d`).
  The offline 50-row acceptance matrix passed: 50/50 config template paths,
  37/37 card copies with runtime actual-byte verification, 10/10 direct-flash
  generated assets, 3/3 blocked rows fail closed, and 0 failures. See
  [PHASE3F_BOOTGUIDE_MATRIX.md](PHASE3F_BOOTGUIDE_MATRIX.md) and
  [bootguide-acceptance.json](../artifacts/phase3f/bootguide-acceptance.json).
- **BootGuide workflow in the original UI:** select and confirm **Ender-3 S1
  Plus** (row 19; STM32F401 V2.4) and require the original `printer.cfg`
  template install to work. For card firmware, the expected generated file is
  `STM32F4_UPDATE/klipper_401_v02.bin` (36,444 B, SHA-256
  `cbbecb95e55babadaf51db406b3e2e4151333546ee70875851d33dbb024e0da7`);
  serial variant `serial/STM32F4_UPDATE/klipper_serial_401.bin` (36,476 B,
  SHA-256 `4b90ad7460fd4f9c0c8b3c55e1743ef26c0b67a80bee5de9056d671f52ae6512`).
  The UI line for these generated assets must result in the exact bytes on
  the USB root, not merely a success toast. The new routing-proxy guard
  verifies the copied bytes and returns code `1005` on any mismatch/missing
  asset; `/files` on ports 80, 8000 and the Mainsail port 8819 now all use
  the guard proxy 8005.
- **BootGuide failure rows to expect:** CR-10 Smart F103 (row 32) and CR-10
  Smart Pro F103 (row 35) are explicitly blocked because pinned Klipper
  v0.14.0 declares 64 KiB flash for F103 and a 64 KiB bootloader leaves zero
  application bytes; Ender-3 V3 SE (row 20, GD32F303RET6) has no pinned v0.14
  target/profile. They must show an explicit error/no false success, never
  fall back to a stale legacy binary. All other models use generated assets or
  explicit USB-only/conditional statuses; 10 models (Ender-3 Pro, Ender-5
  Plus, CR-10 family AVR2560/1284p, Prusa mini/MK3S) use generated direct-flash
  assets with 7 serial variants; only the original vendor implementation
  performs the physical write, and only after the builder verifies the
  manifest-listed asset hash/size.
- **Do not test line-write on a printer MCU during the initial smoke
  acceptance** unless separately authorised with the printer safe (no
  heaters/motion) and recovery ready. The guard/service tests cover the
  offline forwarding path; physical MCU flashing remains its own gate.
- **Firmware Tools Generate → Export:** unchanged original workflow; verify the
  original vendor UI requests reach the real local builder, complete inside
  the normal polling window, and the exported hash equals the builder
  manifest. The RC3 lab validated the flow (STM32F401 36,444 B; AVR/AVR1284p
  variants) with the compatible x86 shell; vendor `qt-browser` click-through
  on physical hardware remains required. STM32F042 and SAMD21E15 remain
  full-featured generic profiles that fail closed; the Phase 3F optimization
  audit (nine optional-feature disables) is **not** enabled as a generic or
  printer release. See [PHASE3F_MCU_OPTIMIZATION.md](PHASE3F_MCU_OPTIMIZATION.md).
- **Builder access control:** on-device `127.0.0.1` requests to
  `/settings/printer/bin/` and `/api/feedback/update_klipper_bin` work; a LAN
  client is denied with 403 by nginx. Do not weaken this to enable remote
  browser generation.
- **Routing proxy health:** `/__sonicpad_health` reports the bounded worker
  pool/queue and `bootguide_guard: true`. The final-image lab kept proxy RSS
  flat and all four Klipper/Moonraker instances ready/idle.
- **Permissions:** `/mnt/UDISK/sonicpad`, `printer_config*`, `printer_logs*`,
  `.crealityprint/{upload,video,snapshot}`, `.sonicpad_moonraker/slot*/database`
  are root-owned `0755`; `/mnt/UDISK` remains stock `1777`. Record `stat`
  evidence; do not weaken modes.
- **Migration:** verify `state/config-migration.json`,
  `state/legacy-db-migration.json`, preserved config backups and real SQLite
  migration on this device's disposable copies. Real LMDB is N/A on this
  snapshot; do not invent migration success.

## 6. Hard stop conditions

- Any artifact hash/decryption mismatch, mixed full/minimal SWU+config pair,
  missing official recovery image, or unverified USB contents.
- FEL not confirmed and no verified UART/U-Boot console with owner acceptance.
- Booted custom UI does not present the official 54.20 update prompt.
- `boot_partition`/`root_partition` inconsistent with running slot, pending
  `swu_*`, active updater, eMMC I/O errors, pstore panic, unstable power,
  insufficient UDISK space, or insufficient time window.
- Any active print/pause or unreachable printer instance when a restart/update
  is proposed. **Never use `--force` to restart a confirmed printing/paused
  instance.**
- New slot boot failure, boot loop/update recursion, interrupted U-Boot write,
  unexpected bootloader write when minimal candidate was selected, or env not
  committed: stop, power off if needed, recover to stock B.
- Any BootGuide firmware copy/line-write attempt using a legacy or unlisted
  path; any false-success toast with no verified target bytes; any attempt to
  overwrite stock B; or any LAN caller reaching builder routes.

## 7. Recovery branches

- **RC4 A won't boot:** switch to B with verified U-Boot env or FEL. Once B
  boots, re-apply a verified full RC4 SWU to A only.
- **A boots but runtime unhealthy:** check `sonicpad-release status` and
  `state/health.json`; let trial roll back or run `sonicpad-release rollback`.
  If no previous runtime exists, fall back to firmware slot B or deliver a new
  firmware; do not corrupt data partitions.
- **Interrupted SWU with pending env:** inspect/clear `swu_mode`,
  `swu_software`, `swu_param`, `swu_next` from console/booted shell before retry.
- **Both slots unbootable:** FEL/PhoenixSuit to official 43.51 (documented, not
  physically proven here); rebuild state by official USB updates. Raw custom
  image restore is unsupported.
- **BootGuide copy fails or reports 1005:** stop; do not manually copy a
  legacy/quarantine path. Record the exact model, asset path, expected hash
  from the manifest and actual USB contents, then recover by Firmware Tools or
  the stock fallback.

## 8. Explicit physical non-goals

Do not flash a printer MCU, move axes/heat/nozzle, write a physical USB, or
modify U-Boot code during the initial RC4 smoke acceptance unless separately
approved. Do not use legacy BootGuide firmware copy/line-write. No public
release is authorised by this document.
