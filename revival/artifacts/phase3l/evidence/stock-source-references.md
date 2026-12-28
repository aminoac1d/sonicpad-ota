# Stock source references (sanitized excerpts/locations, not full vendor files)

All paths are relative to the preserved official 1.0.6.54.20 extracted rootfs.
The RC7 candidate pins Klipper v0.14.0 (`c9559fa…`) and Moonraker
`v0.11.0+985c1d0`; see `stock-reference-freeze.json`.

## Missing Creality Klipper extensions (stock-only symbols)

| Stock contract | Stock location | RC7 upstream status |
|---|---|---|
| Power-loss G-code state save/restore | `usr/share/klipper/klippy/extras/gcode_move.py`: `cmd_CX_SAVE_GCODE_STATE` L270, `cmd_CX_RESTORE_GCODE_STATE` L284, `recordPrintFileName` L232, `cmd_SWAP_RESUME` L228 | absent in RC7 `gcode_move.py` (only standard SAVE/RESTORE_GCODE_STATE) |
| Power-loss/continue-print state machine | `extras/virtual_sdcard.py`: `print_switch`/`*_gcode_coordinate.save`/`*_print_file_name.save` handling L230-235, L820-909, periodic saves L1021-1232; `record_status` L472; `getXYZE` L535 | absent; RC7 upstream virtual_sdcard has no print_switch or save files |
| M600 filament swap and SWAP_RESUME | `extras/pause_resume.py`: `M600` registration L22, `cmd_M600` L200-220; `gcode_move.py:228 cmd_SWAP_RESUME` | RC7 `pause_resume.py` registers only PAUSE/RESUME/CLEAR_PAUSE/CANCEL_PRINT; `SWAP_RESUME`/`M600` absent |
| Print-history recording and status update | `extras/virtual_sdcard.py`: `record_print_history` L311, `update_print_history_info` L338; calls L286, L996, L1018; `gcode.py::_respond_error` L275-288 | absent; RC7 upstream has no record_print_history/update_print_history_info |
| LIDA / AI first-layer and flow detection triggers | `extras/virtual_sdcard.py`: `deal_first_layer_complete_status1/2` L81/L102, `lida_detect` L423, `flow_detect` L719; backend calls `/control/command?method=lida_first_layer_detect`, `lida_flow_detect` | absent from RC7 virtual_sdcard |
| SLR camera / gphoto timelapse hooks | `extras/virtual_sdcard.py`: `check_slr_camera` L612, `_capture_slr_gphoto*` L687-715, `create_video` L476, `timelapse_move` L1381 | absent from RC7 virtual_sdcard (standard Moonraker timelapse component exists) |
| Print lifecycle local log/backend callbacks | `klippy.py::_record_local_log` L302-348 (calls `/settings/machine_info/?method=record_log_to_remote_sererver...`); `extras/virtual_sdcard.py::_record_local_log` L1446 and `_record_local_log_start_print` L1464 (call `record_local_log` start_print/print_exit_upload_log); `extras/tool.py::reportInformation` | absent in RC7 |
| Cloud event helper | `extras/tool.py`: `reportInformation`, `send`, `compress_key701`, `get_print_file_metadata`; call sites `gcode.py` L275-288, `extras/probe.py` L263-264, `extras/bed_mesh.py` L1235-1236, `extras/filament_switch_sensor.py` L54-55, `pause_resume.py` L157/196/236, `virtual_sdcard.py` L245/364/998 | `extras/tool.py` absent; no `reportInformation` event bridge in RC7 |
| Custom print total time | `extras/print_stats.py`: `get_last_total_print_time` L144, `set_total_print_time` L151 | absent from RC7 upstream print_stats (Moonraker history totals present) |
| Vendor-only Klipper modules | `extras/prtouch_v2.py`, `extras/z_compensate.py`, `extras/metadata.py`, `extras/tool.py` | absent in RC7 upstream; `prtouch_v2`/`z_compensate` only needed by V3 SE/KE (unsupported), `metadata.py` covered partly by Moonraker metadata |

## No-change / positive parity observations

- Stock and RC7 `usr/share/fluidd`, `usr/share/mainsail`, `usr/share/web`,
  `usr/share/script` tree SHA-256 values are identical (`stock-reference-freeze.json`).
- `usr/share/fluidd-pad` differs by one patched chunk
  `chunk-26ea2ad3.1462fec7.js` (Phase 3F error UX + Qt request relay) out of 706 files.
- Stock vendor `CrealityPrint` Cython modules differ only by three one-byte
  replacements in `cxthingsboard*.so`: backend port `8003`/`8004` → `8005`
  (routing proxy); no cloud module was removed.
- Stock `etc/init.d` has 42 scripts; RC7 lower has 46 (four new `sonicpad-*`
  runtime services). All stock service scripts still exist except intentional
  overlay-managed modifications listed in the delta.
- Stock `usr/share/klipper-brain/printer_config/config` has 65 cfg files; RC7
  lower has 65 (one helper template changed from `~/gcode_files` to shared
  `/mnt/UDISK/.crealityprint/upload`; 4 presets migrated by Phase 3J).
- Stock prebuilt firmware: 32 files; RC7 lower has 18 active files (14 moved
  to `legacy-mcu-quarantine` or replaced; BootGuide manifest has 20 assets in
  2 directories + 2 F103 64KiB assets, one catalog model `bg-20` blocked).

## Stock Moonraker / nginx / vendor backend

- Stock `usr/share/moonraker/moonraker/components/machine.py` L152/L156
  registers `/machine/multi_machine` and `/machine/get_machine_info`
  (restored by Phase 3K compatibility hook; live HTTP 200 observed 2026-12-27).
- Stock `settings.printer_list` (executed earlier under CPython 3.7.8 qemu-aa,
  Phase 3E) supplies model images/`is_img_touch`; 50 rows.
- Stock nginx port 80 `/machine|printer|server|api|access` → `apiserver` 7125;
  `/settings`, `/files`, `/time_lapse`, `/control`, `/model`, `/slice` → 8004;
  stock per-slot 8012/8013/8014 map to 7126/7127/7128. RC7 replaces vendor
  backend port 8004 with routing proxy 8005 for `/settings|/files|...` and
  adds local-only builder routes; nginx diff has no `/machine` rerouting.
- Stock `usr/share/klipper-brain/CrealityPrint` modules are retained; the
  stock vendor UI routes/JS and browser-side backend calls remain available.
  Phase 3K restored the two removed Moonraker endpoints; see phase3k evidence.
