# Phase 3G — Ender-3 S1 Plus physical MCU acceptance plan

**Date:** 2026-12-24 (Europe/Berlin)  
**Branch:** `phase2d/native-builder-corrections`  
**Target:** physical Ender-3 S1 Plus, board **CR-FDM-V24S1-301 /
V24S1_301 (V2.4)**, MCU **STM32F401**, **64 KiB bootloader**, **USART1
PA10/PA9**, 250000 baud  
**Firmware:** exported RC4 original-ui build
`3749a3f208d644a7a1617be94b83cea3`  
**Status:** owner approved manual SD flash; first attempt did **not** apply
the candidate because the card contained only an unfinished temp file and
no `STM32F4_UPDATE` layout. The old MCU firmware remains intact; MCU
acceptance is not complete. See `PHASE3G_MCU_STATUS_AND_VIRTUAL_SDCARD_FIX.md`.

## 1. Physical board verification

Owner confirmed after powering the printer off/disconnecting it:

- mainboard marking: **CR-FDM-V24S1-301 / V24S1_301 (V2.4)**;
- MCU chip: **STM32F401** (`STM32F401RCT6`/`STM32F401RC` expected marking);
- printer currently powered off and USB disconnected from SonicPad.

This matches the exported image's manifest board profile
`ender3_s1_plus_cr_fdm_v24s1_301_stm32f401_64k` and its selected
bootloader/interface/clock. No F103 board was observed. Evidence is recorded
in `revival/artifacts/phase3f/mcu-acceptance/board-verification.json`; this
step is an owner-reported physical inspection, not a photograph.

The SonicPad currently has no serial MCU device (`/dev/serial/by-id` absent;
the only USB storage device is the UDisk stick), so baseline host/MCU
communication cannot be read until the printer is powered and connected.

## 2. Firmware and recovery assets prepared

Staged outside the git tree at `H:\Ai projects\SonicPad\mcu_acceptance\`
(instruction file: `mcu_acceptance/README.md`):

1. **Install candidate** — the exported `/mnt/exUDISK/klipper.bin`:
   - 36,444 bytes; SHA-256
     `10c982220138a1830107602ff89741afe211ea72648bf2df305fa7e284ecda47`;
   - SD member `STM32F4_UPDATE/Ender3S1Plus_klipper_v0.14.0_10c98222.bin`;
   - zip `Ender3S1Plus_install_candidate_10c98222.zip` (SHA-256
     `3200d8d244cd3af70c498f7696a43ca3e87f80b6a58fa322a5f3663d92ee7f90`).
   - matches the exported manifest outputs.klipper.bin byte-for-byte.
2. **Klipper recovery** — BootGuide generated card asset mapped to Ender-3 S1
   Plus in the RC4 manifest (`f401_64k_usart1`, F401, 64K bootloader,
   USART1):
   - 36,444 bytes; SHA-256
     `cbbecb95e55babadaf51db406b3e2e4151333546ee70875851d33dbb024e0da7`;
   - SD member `STM32F4_UPDATE/Ender3S1Plus_recovery_klipper_cbbecb95.bin`.
3. **Stock factory recovery** — official-lineage Creality Ender-3 S1 Plus
   V2.4 / F401 bundle V2.0.8.25F4 (mainboard bin only for SD):
   - 166,324 bytes; SHA-256
     `f20daee0aed16d5b120a004487cdce3dc22da5ae5aca6978c1b3f210c094d374`;
   - full bundle SHA-256
     `1ee6bce5613609a39dd60c2f790c3f16cb2ff251fb6d7610d04ad2de18879181`;
   - restores standalone stock Marlin (not SonicPad/Klipper); display firmware
     compatibility may require attention. Separate approval required.

The original legacy vendor prebuilt in quarantine was **not** used because
its configuration mapping is not authoritative.

## 3. SD-card procedure (prepared, not executed)

Per Klipper v0.14 Ender-3 S1 F401 guidance and the Creality stock bundle
notes:

- microSD formatted **FAT32**, allocation unit **4096 bytes**, 8–16 GB
  recommended (≤32 GB);
- extract only the candidate zip to the SD root; confirm exactly
  `STM32F4_UPDATE/Ender3S1Plus_klipper_v0.14.0_10c98222.bin`;
- verify SHA-256 on the PC before inserting; no other `.bin` in
  `STM32F4_UPDATE` and none at root;
- printer powered off/unplugged; insert card into mainboard SD slot; power
  on; wait at least 45 s; do not interrupt; power off; remove card
  immediately; delete/move the `.bin` so the bootloader cannot reflash on
  the next boot;
- reconnect USB to SonicPad and power on normally; operator verifies serial
  device and Klipper/Moonraker MCU communication before any motion/heating.

The candidate filename is unique (hash suffix) because the Creality F401
bootloader skips a filename it has already flashed. The bootloader flashes
every `.bin` in `STM32F4_UPDATE` on every boot, so recovery assets must never
share a card with the candidate.

References checked: [Klipper PR #7216](https://github.com/Klipper3d/klipper/pull/7216)
(F401 folder and unique filename clarification), [Marlin Ender-3 S1
README](https://github.com/MarlinFirmware/Configurations/blob/15d3ca8027ae22c7c127c13860e9d153756c0457/config/examples/Creality/Ender-3%20S1/README.md)
(bootloader remembers last filename), and the stock bundle `Notes.txt`
(FAT32 allocation 4096, `STM32F4_UPDATE` required, remove card after update).

## 4. Recovery paths

1. Power off, remove candidate card.
2. Prepare clean FAT32 card with only Klipper recovery zip extracted.
3. Power on ≥45 s, power off, remove card, delete `.bin`, reconnect and
   verify with operator.
4. If Klipper recovery is not usable, stock Marlin recovery (factory
   standalone) only after a separate decision/approval; do not mix with
   SonicPad/Klipper validation.

## 5. Post-flash validation sequence (each step gated by safe observations)

1. **MCU communication:** serial device present, Moonraker/Klipper ready,
   MCU version/build equals exported `v0.14.0+c9559fa-...`, no MCU
   disconnect/shutdown errors.
2. **Temperature readings:** ambient extruder/bed values plausible, targets
   zero, no sensor/verify-heater faults. Then a controlled low-power heat
   test (bed ≤50–60 °C, nozzle ≤150 °C), observe rise and target stability,
   heater fan, then turn off and confirm cooling.
3. **Safety:** query heater/verify_heater/endstop/probe states, limits and
   error state; bed clear, nozzle/CRTouch clean, no filament blob; hands away.
4. **Homing:** `G28` with clear bed and probe attached; verify X/Y endstops
   and BLTouch Z probe trigger, `homed_axes`, safe position; stop on any
   unexpected motion/probe failure.
5. **Controlled test print:** only after 1–4 pass and filament/bed are
   prepared; use a small pre-agreed test G-code, watch first layer and heaters,
   stop on any anomaly; record result and any Z-offset/calibration note.
6. **Final state:** verify RC4 health, slot A raw partition hashes unchanged,
   no SonicPad SWU, no slot A changes; record all evidence in GitHub.

## 6. Hard stops

- Do not flash if board/MCU differs from confirmed CR-FDM-V24S1-301 +
  STM32F401.
- Do not insert the candidate card until the owner explicitly approves manual
  MCU flashing after this plan and hash check.
- Do not run motion/heating if MCU communication, probe, or temperature
  readings are invalid.
- Do not leave the SD card inserted after flashing.
- SonicPad slot A must remain untouched; no SWU reflash; no direct
  `Pass to board` bypass.
