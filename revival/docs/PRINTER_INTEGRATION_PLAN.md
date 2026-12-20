# Printer Integration Plan

**Date:** 2026-12-20  
**Status:** planning only — no printer commands, MCU flashing, Klipper restart or service cutover was performed.  
**Architecture:** Candidate A is selected; alternative OS development is frozen.  
**Scope:** make the real printer a reversible integration target for the private Klipper v0.14.0/Moonraker v0.11.0 runtime without changing the stock installation.

## 1. Observed printer installation

Read-only inspection of the captured UDISK and logs found:

| Item | Observed value |
|---|---|
| Printer model | **Ender-3 S1 Plus** (`printer.cfg` header; `printer_1.yaml` name) |
| Printer size | 300 × 300 × 300 mm |
| Geometry | Cartesian |
| MCU | **STM32F401xC** (`MCU=stm32f401xc`, 84 MHz; 64 KiB bootloader) |
| MCU interface | USB serial, `/dev/serial/by-id/usb_serial_1`, 250000 baud |
| MCU firmware | `v0.13.0-628-g373f200c` (observed in a historical Klipper connection) |
| Vendor Klipper host | `v0.13.0-656-g4cc47cf5` (checkout `4cc47cf5`) |
| Vendor Moonraker | `v0.10.0-20` (checkout `9008485`) |
| Reported custom installation | `current_no: V1.11.04`, `current_version: 20231228` |
| Current stock state | Stock Klipper degraded; the configured printer serial endpoint is absent; no physical printer was accessed |

### Configured printer features

The captured `printer.cfg` uses:

- Cartesian stepper configuration; X/Y endstops, Z probe virtual endstop
- Ender-3 S1 Plus heater/sensor pins and tuned PID values
- `[display_status]`, `[pause_resume]`, and `[include cx_printer.cfg]`, where `cx_printer.cfg` defines `[virtual_sdcard]` at `/root/printer_data/gcodes`
- `[input_shaper]` with saved X/Y shaper types and frequencies (`mzv`, 59.2 Hz and 30.0 Hz)
- `[filament_switch_sensor filament_sensor]`
- `[bltouch]`, `[safe_z_home]`, `[bed_screws]`, and a 5 × 5 `[bed_mesh]`
- `[gcode_arcs]`, `[exclude_object]`
- `[include timelapse.cfg]` and `[include cx_gmcro.cfg]`; `cx_gmcro.cfg` defines a G29 macro
- Moonraker file-management/history/update-manager sections and four printer-instance directories on UDISK

The captured configuration is authoritative; the plan does not replace or rewrite its calibration values.

## 2. Compatibility assessment

### Klipper 0.14 host / MCU protocol

The host and MCU must be treated as one protocol pair. The current printer MCU runs **v0.13.0-628**, while the selected private runtime is **v0.14.0**. Klipper's MCU protocol dictionary and commands are generated from the corresponding source tree; a host/MCU version gap is a protocol-risk boundary even when individual commands appear compatible. The klippy log is the place where a protocol mismatch or unknown-command failure would appear.

**Required before any real motion or heating command:**

1. Build a Klipper v0.14.0 MCU firmware for `stm32f401xc`, 64 KiB bootloader, 84 MHz, USART1 PA9/PA10, 250000 baud.
2. Keep the current printer MCU firmware image or vendor programming path recoverable before changing it.
3. Flash the printer MCU only in a separately approved maintenance window, using the printer's documented SD/USB bootloader path; never use the Sonic Pad to issue heating or motion commands during flashing.
4. Reconnect and verify exact host/MCU protocol compatibility in a dry, non-heating session before any print.

The existing vendor Klipper v0.13 installation must remain available for rollback until the v0.14 pair is verified. No MCU flash is part of Phase 1.

### Klipper v0.14 frontend modules

The C3 minimal runtime deliberately omitted optional frontend modules. The following are required for this printer and must be present in the integrated runtime:

- `display_status` (status for the frontend; it gracefully handles missing `virtual_sdcard`)
- `pause_resume` (pause/resume/cancel endpoints and macros)
- `virtual_sdcard` (required by `[exclude_object]` and gcode job execution paths; configured in `cx_printer.cfg`)
- `exclude_object`, `gcode_arcs`, `input_shaper`, `bltouch`, `bed_mesh`, `safe_z_home`, `filament_switch_sensor`, `heater_fan`, and the `gcode_macro` engine used by `cx_gmcro.cfg`

The exact v0.14.0 source tree must be used to build/validate these modules; no stock `/usr/share/klipper` files are to be modified.

### Moonraker 0.11 and file-manager warnings

The selected runtime is Moonraker v0.11.0, while the installed custom stack is v0.10.0-20. Plan:

- Restate the `[file_manager]` configuration against the 0.11 schema and remove deprecated or redundant path keys.
- Set explicit `config_path` and `log_path` for this instance, or keep the managed symlink behavior consistent with the selected API mode.
- Keep `check_klipper_config_path` and `enable_object_processing` behavior explicit and tested.
- Confirm a clean startup with no file-manager path/deprecation warnings before physical integration.
- Keep the current Moonraker database/configuration backed up and writable only in the owned runtime/UDISK location.

### Additional compatibility items

- `printer.cfg` includes vendor custom macros (`cx_gmcro.cfg`, `timelapse.cfg`) and references a 4-instance layout; validate each included file and its macro context under v0.14 before enabling a UI.
- The current log contains a historical `Lost communication with MCU 'mcu'` event and, later, repeated missing `/dev/serial/by-id/usb_serial_1` errors. Do not treat the printer as currently healthy; do not attempt a reconnect until the physical printer and cable are intentionally in scope.
- The vendor custom firmware is not an official stock baseline. Do not overwrite either custom A/B rootfs slot during integration.

## 3. Reversible integration sequence (future approval required)

No step below is executed in Phase 1.

1. **Freeze and verify backups.** Confirm the encrypted Phase 1 backup, key access, hashes and restore-readiness report.
2. **Revalidate the selected runtime offline.** Confirm Klipper v0.14.0, Moonraker v0.11.0, all required modules, Python/clock compatibility and frontend startup in the disposable environment.
3. **Prepare a separate runtime instance.** Use the Candidate A runtime under `/mnt/UDISK/sonicpad-runtime` on an unused/loopback-scoped port; do not replace the stock `/usr/share` or `/etc/init.d` services. Keep the stock printer instance untouched.
4. **Validate the configuration non-physically.** Load the captured `printer.cfg` against the v0.14 host in a simulated/no-MCU or safe test mode, checking every optional module and macro; no heating, homing, motion or printer serial connection.
5. **Prepare printer MCU firmware separately.** Build the matching v0.14.0 STM32F401xC image; preserve the previous vendor firmware and programming instructions. Do not flash yet.
6. **Obtain a maintenance window and explicit approval.** Back up the printer MCU state/configuration and physical setup; confirm the correct mainboard revision and bootloader; flash only the approved MCU image.
7. **Run a no-heat, no-motion verification.** Confirm MCU version/protocol, endstop/probe states and configuration validity; any heating/motion test is a separate approval.
8. **Cut over one instance at a time.** If needed, route one UI/API instance to the Candidate A runtime; keep the vendor instances 2–4 and rollback path available.
9. **Rollback.** Stop the Candidate A instance, restore the previous configuration/database snapshot, and return to the vendor v0.13 stack; do not reflash stock unless a later recovery decision explicitly requires it.

## 4. Calibration and data preservation

- Preserve the captured UDISK and overlay images and the UDISK file archive before changing any printer configuration.
- Do not overwrite `printer.cfg`, `.moonraker.conf.bkp`, `printer.cfg.bak`, `cx_printer.cfg`, `cx_gmcro.cfg`, `timelapse.cfg`, Moonraker databases or logs.
- The saved input shaper, PID, BLTouch offsets, bed-mesh configuration and per-instance data are part of the legacy target.
- Any future runtime config must point to an owned copy or compatible symlink; a failed runtime must not alter the captured files.

## 5. Phase 1 decision

**Printer integration:** not executed; ready only for a separately approved future maintenance/test phase after the items in sections 2–3 are completed. No G-code, homing, heater, probe, MCU flash or physical printer connection was issued.
