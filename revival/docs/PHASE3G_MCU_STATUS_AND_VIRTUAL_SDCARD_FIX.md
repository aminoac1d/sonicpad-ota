# Phase 3G — MCU version check and persistent virtual_sdcard path fix

**Date:** 2026-12-24 (Europe/Berlin)  
**Branch:** `phase2d/native-builder-corrections`  
**Device:** physical SonicPad `spad-d399`, RC4 slot B  
**Status:** **MCU firmware does NOT yet match the generated v0.14.0 build**;
manual SD flash must be retried with a correctly prepared card. The
virtual_sdcard G-code path mismatch is fixed, deployed, and validated across
all four slots. No heating, homing or print command has been sent.

## 1. Connected MCU version vs generated build

After the first manual SD-card attempt and serial-path correction, Klipper
connected to the physical printer and reported:

| Field | Verified value |
|---|---|
| Klipper host `software_version` | `v0.14.0+c9559fa` |
| **Connected MCU `mcu_version`** | **`v0.13.0-628-g373f200c`** |
| MCU build compiler | gcc 8.3.1 20190703 / binutils 2.35.2 |
| MCU constants | `stm32f401xc`, 84 MHz, serial PA10/PA9, 250000 baud |
| **Generated build expected MCU version** | **`v0.14.0+c9559fa-20261224_215947-spad-d399`** |
| Version match | **NO — generated image was not flashed** |

The actual connected MCU firmware is the **old v0.13.0 firmware**, not the
exported build from `3749a3f208d644a7a1617be94b83cea3`. Therefore the
redundant-flash skip condition is **not** met; flashing remains required.
The old image is intact and responsive, so the printer is not bricked.

Live baseline with heaters off (after the fix; no heating/motion commands):
extruder `~19.8 °C`, bed `~16.9–17.0 °C`, targets 0, Klippy ready,
webhooks ready, no heater fault. Earlier samples after first connection were
extruder 16.93 °C / bed 16.57 °C.

### USB serial path change

Klipper initially could not connect because the cable was reconnected to a
different SonicPad USB port: `printer.cfg` expected
`/dev/serial/by-id/usb_serial_1`, while the CH340 enumerated as
`usb_serial_2` (vendor udev maps physical ports to `usb_serial_1..4`).
`/mnt/UDISK/printer_config/printer.cfg` was backed up to
`printer.cfg.pre-serial-20261224T221008Z.bak` and only the `[mcu] serial:`
line was updated to `usb_serial_2`; Klipper restarted and connected. The
front/panel SD card slot used for the flash attempt is the correct mainboard
update slot; the failure was not a slot problem.

### Why the first SD flash did not apply

The owner inspected the card after the attempt and reported the root
contained only `System Volume Information` and
`klipper.bin.tmp.0681aea9802743ca8fe1dd6db6fbadfe` — **no
`STM32F4_UPDATE` folder and no final candidate `.bin`**. The printer screen
showed the normal old UI/icons with no visible update. The bootloader
therefore skipped the update. The `.tmp` file is an unfinished export/copy
artifact and must not be renamed or used.

Record: `revival/artifacts/phase3f/mcu-acceptance/mcu-flash-attempt-1.json`.

## 2. virtual_sdcard G-code path mismatch

Before the fix:

- `/mnt/UDISK/printer_config/cx_printer.cfg` (slot 1) had
  `path: /root/printer_data/gcodes` — a non-existent path;
- Moonraker's registered `gcodes` root and original Creality upload target is
  `/mnt/UDISK/.crealityprint/upload` (also reached by
  `/root/gcode_files -> /mnt/UDISK/.crealityprint/upload`);
- Moonraker slot 1 warned:
  `GCode path received from Klipper does not match expected location.
  Received: '/root/printer_data/gcodes' Expected: '/mnt/UDISK/.crealityprint/upload'`;
- slots 2–4 had no `cx_printer.cfg`; the common default template
  `/usr/share/klipper-brain/printer_config/config/cx_printer.cfg` used
  `~/gcode_files`.

### Persistent fix

Added `revival/tools/phase3g_virtual_sdcard_fix.py`:

- rewrites the `[virtual_sdcard]` path to the canonical shared root
  `/mnt/UDISK/.crealityprint/upload` in **all four** slot config directories
  (`printer_config`, `printer_config2`, `printer_config3`,
  `printer_config4`);
- creates the missing slot helper files for slots 2–4 (minimal
  `[virtual_sdcard]` section), preserves comments/other sections and all
  existing G-code files;
- keeps `/root/gcode_files` pointing to the same upload root;
- updates the common default template so future config installs get the
  canonical path;
- supports `verify` and `rollback`, with backup/manifest under
  `/mnt/UDISK/sonicpad/hotfix/`.

Applied live at 2026-12-24T22:41:40Z; backup/manifest:
`/mnt/UDISK/sonicpad/hotfix/virtual-sdcard-20261224T224140Z`.
After: every slot `cx_printer.cfg` has SHA-256
`ce8b14174e0599f54355eb79d363a9c5c96b3a04c435325df253b988020a7e78`
and path `/mnt/UDISK/.crealityprint/upload`; common template SHA-256
`7814e00eac6cd4e03993a0503cff79d5b3bb5073b0dc149877b6633f84440d1d`.

`revival/tools/phase3g_virtual_sdcard_hotfix.py` installed the reconciler as
`/usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py` and added an idempotent
boot hook to `/usr/lib/sonicpad/runtime_boot.sh` (which runs at START=54,
before Klipper/Moonraker). Backup:
`/mnt/UDISK/sonicpad/hotfix/virtual-sdcard-hook-20261224T224138Z`;
patched runtime_boot SHA-256
`bd5bfd6929ddeadec22f4533c302ade5afc51098ccfd5ac95184fb726c48b35e`
(`sh -n` passed). The hook re-reconciles all four slots at every boot and is
a no-op when already correct.

### Validation

- Klipper slot 1 restarted: `/printer/info` **ready**, host
  `v0.14.0+c9559fa`; Moonraker `/server/info` `warnings: []`;
  `virtual_sdcard` object present (`file_path:null` at idle).
- `/server/files/roots` on ports 7125–7128 all report
  `gcodes: /mnt/UDISK/.crealityprint/upload`.
- Uploaded a distinct small G-code file through each slot's Moonraker
  `/server/files/upload` endpoint (ports 7125–7128): all four returned
  HTTP 201, files appeared on disk with matching SHA-256 and in the gcode
  list of **all four** Moonraker ports. Upload dir was empty before and
  after; no user files existed and none were deleted.
- Klipper file access: `M23 phase3g_path_check_slot1.gcode` returned
  `{"result":"ok"}`; `virtual_sdcard.file_path` became
  `/mnt/UDISK/.crealityprint/upload/phase3g_path_check_slot1.gcode`,
  `file_size:84`, **`is_active:false`**. `SDCARD_RESET_FILE` cleared the
  selection to `file_path:null`; no print or motion occurred.
- Original Creality UI compatibility is retained: uploads remain in the
  original shared `.crealityprint/upload` directory; the
  `/root/gcode_files` legacy symlink is intact; Moonraker's expected root
  and warning are resolved; slot 1 Klipper reads files at that root.
- Tests: **119 tools tests passed**, including six new tests for all-slot
  rewrite, file preservation, symlink/default-template handling,
  idempotence, rollback, and boot-hook patching.

Evidence:
`revival/artifacts/phase3f/mcu-acceptance/virtual-sdcard-upload-validation.json`
and `mcu-and-virtual-sdcard-status.json`; backups/manifests copied to
`revival/artifacts/phase3f/mcu-acceptance/virtual-sdcard-backup-manifest*.json`.

## 3. Current physical acceptance status and next action

Not yet complete:

1. **Rebuild the microSD card** from
   `Ender3S1Plus_install_candidate_10c98222.zip` using
   `Expand-Archive` (or a clean copy of its `STM32F4_UPDATE` folder) so the
   card root is exactly:
   `STM32F4_UPDATE/Ender3S1Plus_klipper_v0.14.0_10c98222.bin`,
   36,444 bytes, SHA-256
   `10C982220138A1830107602FF89741AFE211EA72648BF2DF305FA7E284ECDA47`.
   Confirm with `Get-ChildItem` and `Get-FileHash`; remove the `.tmp` file
   and any other `.bin`. See `mcu_acceptance/README.md`.
2. With the printer powered off, insert into the **same front SD card
   reader**, power on, wait ≥45 s, power off, remove the card immediately,
   remove the `.bin` from the card, reconnect USB, power on normally.
3. Operator re-checks that MCU version is
   `v0.14.0+c9559fa-20261224_215947-spad-d399`. Only then proceed with:
   temperature/safety validation → homing → controlled test print, with
   bed clear, probe attached, hands away, and operator watching.

Until the MCU reports the generated v0.14.0 version, treat the new firmware
acceptance as **not performed** and do not claim physical firmware
acceptance. SonicPad slot A remains untouched; no SonicPad SWU was flashed;
no printer MCU flash command was sent by the operator/agent.
