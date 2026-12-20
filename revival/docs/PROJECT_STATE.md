# SonicPad Revival — Project State (Phase 1)

**Date:** 2026-12-20  
**Architecture:** Candidate A selected — original Creality OS/kernel/UI/hardware services plus an independent modern CPython runtime.  
**Alternatives:** Debian, Alpine and Buildroot are frozen as fallbacks; no further development without a confirmed blocker.  
**Phase verdict:** Phase 1 preservation and recovery planning **complete**. Read-only storage inventory, encrypted backups, structural validation, official-resource verification and printer-integration planning are recorded. **No restore, firmware flash, reboot, service cutover or printer command was performed.** RPMB could not be read and is an explicit gap.

## 1. Current technical state

| Area | State |
|---|---|
| Original OS/kernel | Linux 4.9.191 aarch64; no kernel, glibc, vendor Python or stock service modification |
| Selected modern runtime | CPython 3.12.16, Klipper v0.14.0, Moonraker v0.11.0, private python-can overlay and clock compatibility guard |
| Phase 0C-5 physical test | **PASS:** one approved 600-second isolated runtime test; stock PIDs/HTTP/config hashes unchanged; test root/staging removed |
| Device storage | eMMC `DG4008`, 7,820,083,200-byte user area, 12 GPT partitions; boot0/boot1 4 MiB each; RPMB 4 MiB (read `EIO`) |
| Active slot | `boot_partition=bootA`, `root_partition=rootfsA`; `swu_version=1.0.6.43.51`; no pending `swu_*` |
| A/B state | `rootfsA`/`rootfsB` are **identical custom SquashFS V1.11.04 images**; `bootA`/`bootB` are identical custom boot images; no stock fallback slot |
| Custom rootfs | SquashFS 435,501,956 B, built 2026-05-16; base release label `tina.yekaifeng.20231228.071304` / `3.5.1`; embedded report `V1.11.04` |
| Custom software | Klipper checkout `4cc47cf5` (`v0.13.0-656-g4cc47cf5`), Moonraker checkout `9008485` (`v0.10.0-20`) |
| Persistent data | `/mnt/UDISK` ext4 (6.37 GB; ~37 MiB used); `/overlay` ext4 (300 MiB); `/sys/fs/pstore` |
| Backups | 20 encrypted files, 1,634.2 MiB; raw partition/area set, file tars, metadata and final state; AES-256 GPG with separate key |
| Reconstructed full raw image | 7,820,083,200 B, SHA-256 `01b7be9a…`; GPT and all slices verified with 0 mismatches; not separately retained |
| Printer | Ender-3 S1 Plus; STM32F401xC; USB serial `/dev/serial/by-id/usb_serial_1`, 250000 baud; MCU `v0.13.0-628-g373f200c`; stock Klipper degraded/missing endpoint |
| Recovery proof | Official and reconstructed resources are hash/archive/structural verified; **no physical recovery is proven** |
| Firmware deployment | Not started; stock/legacy slots untouched |

## 2. Phase 1 deliverables

- [DEVICE_STORAGE_MAP.md](DEVICE_STORAGE_MAP.md) — exact eMMC/partition geometry, filesystem roles, A/B state and persistent data.
- [BACKUP_VERIFICATION_REPORT.md](BACKUP_VERIFICATION_REPORT.md) — acquisition method, hashes, offline validation, encryption/decryption checks and live-consistency limits.
- [STOCK_RECOVERY_GUIDE.md](STOCK_RECOVERY_GUIDE.md) — verified official Creality recovery/update resources and documented procedures; not executed.
- [LEGACY_RECOVERY_PLAN.md](LEGACY_RECOVERY_PLAN.md) — legacy V1.11.04 preservation and recovery decision tree; custom image is not an official PhoenixSuit image.
- [PRINTER_INTEGRATION_PLAN.md](PRINTER_INTEGRATION_PLAN.md) — Ender-3 S1 Plus/MCU compatibility and reversible integration plan; not executed.
- [PROJECT_STATE.md](PROJECT_STATE.md) — this state record.

Phase 0C-2/0C-3/0C-4/0C-5 reports remain available.

## 3. Preservation and recovery targets

### Target 1 — Official stock baseline

- Official Firmware Helper repository: [CrealityOfficial/Creality_Sonic_Pad_Firmware](https://github.com/CrealityOfficial/Creality_Sonic_Pad_Firmware), verified commit `9c1c1c7be95885f630e5030a27dbbad3c62f29e0`.
- PhoenixSuit-compatible recovery image `t800-sonic_lcd_uart0-1.0.6.43.51.img`: 921,485,312 B, SHA-256 `d9247da6653d2f2e5af3082d65d5a88d24b6ef8e07ce63f5a11f0d0de924cef7`; split archive passed 7-Zip integrity; Windows/macOS PhoenixSuit archives passed integrity tests.
- Official latest stock package `Creality_Sonic_Pad_V1.0.6.54.20.rar`: SHA-256 `c3fe60aba85ce73b6cfcd98380608097932cafa54b8819fa40366fe21ab41293`; contains the 1.0.6.54.20 SWU update (kernel/rootfs/U-Boot) for the inactive slot; not a PhoenixSuit recovery image.
- These are preserved separately from the device's custom state. **No physical stock recovery was attempted.**

### Target 2 — Existing legacy custom installation

- The current V1.11.04 custom installation is fully identifiable in the rootfs and UDISK metadata.
- Raw A/B boot/rootfs images, GPT areas, boot environment, overlay, UDISK, pstore and private partitions are encrypted and hash-verified.
- File-level UDISK/overlay tars were extracted and checked; the restored `printer.cfg` hash matched the captured value.
- The custom image can be reconstructed as a **raw eMMC image** from the encrypted pieces, but it cannot be reconstructed into a Creality-supported PhoenixSuit image with the verified toolset. No official V1.11.04 image was found.
- No restoration was attempted; raw restore remains unproven.

### Target 3 — Future SonicPad Revival release

- Candidate A runtime remains the selected direction; alternative OS development is frozen.
- The future Revival release has not been installed. Any future deployment must keep the stock and legacy targets independent, must not overwrite original encrypted backups, and requires separate approval and validation.
- The private runtime should be exercised through the existing offline/disposable and physical gates before any persistent installation.

## 4. Outstanding engineering corrections

The following Phase 0C-5 observations remain recorded and must be addressed before future production use:

1. **Monitor scheduling drift:** the internal monitor's nominal 5-second loop measured an average **7.65-second** check cycle (79 checks over 596.8 s). Correct scheduling if strict 5-second cadence is required.
2. **Accurate packaged version metadata:** runtime `Git version`/`software_version`/`moonraker_version` reported `?` because the packaged source lacks VCS/package metadata. Embed accurate versions in the package; the source pins remain verified.
3. **Moonraker file-manager warnings:** the Phase 0C-5 minimal runtime produced file-manager path/deprecation warnings. The current legacy Moonraker log reports no startup warnings, but the future runtime must use the Moonraker 0.11 schema, explicit paths and a clean startup.
4. **Required Klipper frontend modules:** the minimal runtime omitted optional frontend modules; the real printer requires `display_status`, `pause_resume` and `virtual_sdcard` (the latter is referenced by `[exclude_object]` and the printer's custom include) plus the other configured modules.
5. **Clock compatibility guard:** preserve the private `clock_getres` compatibility guard and its physical/offline verification; do not replace it with raw vendor clock resolution calls.

Additional open items:

- **RPMB unreadable:** normal read returned `EIO`; no RPMB/keybox backup exists.
- **Live filesystem consistency:** overlay and UDISK raw images show `needs_recovery`; strict consistency requires a future maintenance window.
- **No stock fallback on device:** both A/B rootfs and boot slots are custom.
- **V1.11.04 image status:** the image is a custom rootfs, not an official signed recovery image; raw-only reconstruction status is recorded in [LEGACY_RECOVERY_PLAN.md](LEGACY_RECOVERY_PLAN.md).
- **Printer/MCU protocol:** current MCU `v0.13.0-628` versus selected host `v0.14.0`; matching MCU firmware and a separately approved flash are required before real motion/heating.
- **Printer integration:** Ender-3 S1 Plus; current stock Klipper is degraded and the printer serial endpoint is absent; no physical printer access occurred.
- **Firmware deployment / factory-reset seed:** not authorized in Phase 1.

## 5. Resource and capability summary

- Device RAM: 2,030,720 kB; no swap. Phase 0C-5 physical test minimum `MemAvailable` was 1,336,360 kB; minimum UDISK was 5,602,744 kB.
- Current UDISK: 5,993,772 KiB total, 37,252 KiB used, 5,940,136 KiB available at final read-only check.
- Backup health: 135 probes, max 1-minute load 2.02, minimum `MemAvailable` 1,396,460 kB, zero eMMC I/O errors; eMMC `life_time=0x01 0x01`, `pre_eol_info=0x01`.
- Encrypted vault: 20 files, 1,634.2 MiB; key separate. Official resources and private vault are outside the public branch.
- Reconstructed full user-area image: 7,820,083,200 B, SHA-256 `01b7be9acfe608c742c8b0e0673622e74503bc0daed5e9eaf07eab3ccedc78d1`; all 12 partitions and GPT head/tail matched slice checks.
- Workstation capacity at start: H: about 2,407 GiB free; WSL root about 795 GiB free.

## 6. Readiness

| Gate | Status |
|---|---|
| Device storage inventory | **DONE** |
| Read-only device preservation | **DONE** with RPMB exception |
| Encrypted backups and decryption/restoration checks | **DONE** |
| Official recovery resource verification | **DONE** (structure/hash only) |
| Legacy recoverability analysis | **DONE** (raw-only; no supported custom PhoenixSuit image) |
| Printer integration plan | **DONE** (not executed) |
| Physical restore / flash / bootloader operation | **NOT AUTHORIZED; not attempted** |
| Future Revival deployment | **NOT STARTED** |

**Phase 1 conclusion:** preservation and recovery planning are complete; the next step is a separately approved restore/recovery proof or integration phase. Do not claim any recovery image is proven until it is tested on the physical device.
