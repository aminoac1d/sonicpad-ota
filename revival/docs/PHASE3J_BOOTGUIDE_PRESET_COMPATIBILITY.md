# Phase 3J — Universal BootGuide preset compatibility and live RC7 recovery

Date: 2026-12-27 (UTC). Target: live SonicPad `spad-d399` (`192.168.178.70`), RC7
runtime `1.0.6.54.27-rc7`. No MCU flashing, heating, motion, factory reset or
RC8 build was performed.

## Outcome

The newly registered **Ender-3 S1 Plus in slot 2** is recovered and ready:

* Klipper `v0.14.0+c9559fa` state at `/printer/info`: `ready` (`Printer is ready`).
* MCU connected on `/dev/serial/by-id/usb_serial_2 -> /dev/ttyUSB0`
  (USB `1a86:7523`); `mcu_version =
  v0.14.0+c9559fa-20261224_215947-spad-d399`; `print_stats.state = standby`;
  heaters at target 0 / room temperature (no heating or motion commands issued).
* Health supervisor: `healthy: true`, current `errors: []`,
  `klipper_errors: []` at sample 296 (2026-12-27T11:02:27Z).
* Slot 2 complete helper closure:
  `cx_printer.cfg`, `cx_gmcro.cfg`, `timelapse.cfg` with stock hashes
  (`timelapse.cfg` SHA-256 `932de292…dba00873`).
* `printer.cfg` SHA-256 `9c18098f1338e4e6dea76596f7c1a61eca6cc154c9d2571a2a79db1e762dfeae`
  (vendor `copy_file`-adapted Ender-3 S1 Plus, `serial:
  /dev/serial/by-id/usb_serial_2`).

The original BootGuide UI was not replaced. Its original `/files/ copy_file`
and `/settings/machine_info/?method=restart_klipper_and_mcu` calls were used
end-to-end; an unsupported-model registration was rejected with the existing
`4331` error shape and left its target slot byte-identical.

## Root cause fixed

The vendor `copy_file` handler copies the main preset and `cx_printer.cfg` /
`cx_gmcro.cfg`, but never `timelapse.cfg`. Slot 1 previously masked this with
a 0-byte placeholder. On the fresh slot 2, Klipper halted at boot:

```
Include file '/mnt/UDISK//printer_config2/timelapse.cfg' does not exist
Printer is halted
```

The old health monitor considered process freshness and port checks enough
and reported `healthy: true` while Klipper was halted.

The compatibility layer adds:

1. **Compatibility manifest** (`artifacts/phase3j/bootguide-compat-manifest.json`,
   installed at `/usr/lib/sonicpad/bootguide-compat-manifest.json`):
   explicit status for all **62 bundled presets** and all **50 catalog models**:
   * presets: 45 `ready`, 4 `migrated`, 7 `compatible_non_catalog`, 2
     `unsupported`, 2 `disabled_pending_safety`, 1 `excluded_test_fixture`,
     1 `excluded_user_placeholder`;
   * catalog: 45 `ready`, 4 `migrated`, 1 `unsupported` (only `bg-20`
     Ender-3 V3 SE remains unsupported).
   Each preset carries stock SHA-256/length, helper closure, migration list,
   original/adapted fingerprints, adapted hash and validation result.
2. **Recursive transactional helper installer**
   (`phase3j_bootguide_compat.py`): resolves nested `[include]` closure from
   the stock config directory, copies only missing/known-stale helpers,
   preserves unknown user-customized helpers, backs up every changed target,
   writes atomically, validates the assembled config with the real pinned
   Klipper v0.14 loader, and rolls back all file changes on failure. All four
   slots are handled by one transaction/lock path; `reconcile-all` is called
   by `runtime_boot.sh` before Klipper services start.
3. **Real Klipper v0.14 validation**
   (`phase3j_klipper_config_check.py`): runs the active release Python3.12 and
   real `Printer._read_config()` (includes, all module option validation,
   unused/deprecated options), with no MCU connection or service restart.
   A boot hook validates configured slots before Klipper starts.
4. **Django middleware** in the original `manage.py` entrypoint
   (`SonicPadBootGuideConfigMiddleware`): wraps only POST `/files/` `copy_file`
   requests whose target is one of the four `printer_config*/printer.cfg`
   paths. It:
   * rejects unsupported/laser/test presets **before** the vendor writes;
   * snapshots the target slot before vendor writes and restores it exactly if
     vendor copy or validation fails;
   * runs helper installation + real Klipper validation after vendor copy;
   * leaves the original `0000` response untouched on success and returns the
     original UI's `4331` + `data.reason` error shape on failure.
5. **Health monitor fix** (`printer_state.py` + `health_supervisor.py`):
   `/printer/info` is queried and a configured Klipper instance is healthy
   only when `state == ready` and `klippy_connected == true`. An `error`,
   `shutdown`, startup, disconnected or unknown Klipper state adds
   `slot N: Klipper not ready: <state_message>` and cannot produce
   `healthy: true`.

## Verified schema migrations (4 presets)

Only the four presets with real Klipper v0.14 config errors received migrations;
all other ready presets are byte-identical to their stock config.

| Preset | Change | Hardware/behaviour preservation |
|---|---|---|
| `printer-CrM4-401.cfg` | `[output_pin power] static_value: 1` → `value: 1` + `shutdown_value: 1` | Startup value and shutdown state stay explicit; all pin definitions and hardware data untouched |
| `printer-Ender5plus-AVR2560.cfg` | `max_accel_to_decel: 7000` → `minimum_cruise_ratio: 0.0` (`1 − 7000/7000`) | Same acceleration/velocity relationship, max_accel 7000 preserved |
| `printer-Flsun-Q5-407.cfg` | `minimum_cruise_ratio: 0.3333333333333333` (`1 − 2000/3000`) and `CX_SAVE_CONFIG` → `SAVE_CONFIG` | Flsun geometry/pins/calibration sections untouched; standard save-config hook equivalents |
| `printer-Flsun-SR-407.cfg` | `minimum_cruise_ratio: 0.5` (`1 − 2000/4000`) and `CX_SAVE_CONFIG` → `SAVE_CONFIG` | Same |

Unsupported configs are never silently rewritten:

* **Ender-3 V3 SE** (`bg-20`): vendor-only `prtouch_v2`/`z_compensate`
  sections and `Z_OFFSET_AUTO`, `Z_OFFSET_CALIBRATION`,
  `CX_PRINT_LEVELING_CALIBRATION`, `CXSAVE_CONFIG` commands have no pinned
  Klipper v0.14 implementation; GD32F303RET6 has no pinned upstream target.
  Kept unsupported/builder-blocked.
* **Ender-3 V3 KE** non-catalog preset: partial vendor config, same missing
  modules; kept unsupported.
* **Ender-3 Laser / Ender-3 S1 laser print** non-catalog profiles: candidate
  `[pwm_tool]` migration was validated offline, but both stay
  `disabled_pending_safety` pending dedicated laser safety validation.
* `printer_test.cfg` / `printer_user.cfg`: test fixture/placeholder, excluded.

## Blocked catalog models — genuine upstream investigation

Evidence: `artifacts/phase3j/f103_64k_upstream_investigation.json` and the
offline build manifest embedded there.

* **CR-10 Smart (`bg-32`) and CR-10 Smart Pro (`bg-35`), STM32F103 64KiB
  bootloader** — genuine upstream support was present all along. Upstream
  Klipper commit `91a27ef` (2016) added the 64KiB bootloader on STM32F103;
  pinned v0.14 `src/stm32/Kconfig` exposes `STM32_FLASH_START_10000` for
  `MACH_STM32F1` (including `MACH_STM32F103`), and
  `src/generic/armcm_link.lds.S` uses `LENGTH=CONFIG_FLASH_SIZE` (64KiB) from
  application address `0x8010000`. Our previous builder validation wrongly
  computed `flash_limit = FLASH_SIZE − offset = 0` and treated
  `FLASH_SIZE` as total physical flash. The builder now models
  `app_flash_size` (64KiB) and `physical_flash_size` (F103xE 512KiB)
  separately and enforces both.
  * Shared build `f103_64k_usart1_pa0` (USART1, 8MHz, 64KiB bootloader,
    `CONFIG_INITIAL_PINS="PA0"` for the Pro; non-Pro config does not use PA0)
    produced a **34,760-byte** `klipper.bin`, entry `0x8010000`,
    vector reset `0x8015271`, validation `flash_limit=65536`,
    SHA-256 `5cc598c2e13b55cccfbdea25c2959288d25e625af257a24ad84a0ef8a680daf8`
    (same bytes for the two vendor asset paths).
  * Both catalog rows are now `restored_offline_conditional` (not claimed
    hardware-validated; no MCU flashing was done). Updated BootGuide manifest
    (20 assets, 2 directories, only `bg-20` blocked) and both new firmware
    asset files were installed on live RC7.
* **Ender-3 V3 SE (`bg-20`)** — no genuine upstream v0.14 solution: no
  GD32F303 target in Klipper v0.14/master Kconfig; `prtouch_v2`/`z_compensate`
  are vendor binary modules without upstream source. Remains blocked.

## Live deployment record

### Backup and idle check (before any write)

* Idle check at `2026-12-27T10:28:40Z`: configured slots `[2]`, unused
  `[1,3,4]`, **busy_slots `[]`**, failed_slots `[]`, unknown_slots `[2]`
  (Klipper halted on missing include), no trial/restart pending. Because
  Klipper was halted and no print state existed, there was no active print;
  no heater target or motion occurred.
* Full pre-deploy backup:
  `/mnt/UDISK/sonicpad/recovery-backups/pre-bootguide-compat-20261227T102944Z`
  and archive `…tar.gz`:
  * bytes `2,584,370`;
  * archive SHA-256 `9ac96d7924ac0e102674ce3440b4d71ef67469cb639044927d704dffa2fc2b0a`;
  * 97 file records (system compatibility targets, all four printer config
    trees, user upload directory, UI state, state files);
  * manifest SHA-256 `acaa1c9da89dfa06049ceaab1e0b9c8c63162f2355124f06da394d6e94d9da0c`;
  * downloaded copy verified with identical size and SHA-256.
  Evidence: `artifacts/phase3j/live/pre-deploy-backup-summary.json`,
  `pre-deploy-backup-manifest.json`, `idle-check.log`.

### Rollout

* Final stage archive SHA-256
  `fe5486ab8c708ed74bfe413db3de85e81ea89f7f31572bb6bf449cb1a730bae6`.
* Initial apply backup:
  `/mnt/UDISK/sonicpad/recovery-backups/bootguide-compat-hotfix-20261227`
  (10 changed files: compat module, Klipper validator, compatibility
  manifest, BootGuide manifest, two F103 firmware assets, health supervisor,
  printer state, `runtime_boot.sh`, `manage.py`). Subsequent module updates:
  `…-20261227b`, final `…-20261227c` (only compat module changed each time).
* Installed SHA-256:
  * `phase3j_bootguide_compat.py`: `f8a901740040de8d8e02c0ea82e76ce5e7266f914442f5823df556044f668a5e`
  * `phase3j_klipper_config_check.py`: `88c4920268c46dcf02541aafe00cf5b586404a3db55c546700a59a922e8a1498`
  * `bootguide-compat-manifest.json`: `e5c30fe7b64debf527c59108817f04262dc5756c03eb738caa85ef2bbca61239`
  * `bootguide-manifest.json`: `66642e11d445610f48ba67d6b531ec44dab0e84bb1d5b2751ec973d5d61a8fc3`
  * `health_supervisor.py`: `e9f718c757043cf45c661facb2f1498e8b3a577c53884e9dc74a8c39c93d2bfb`
  * `printer_state.py`: `14cce0fd0133db11058fdb7b94ce2dd294759851be27125d4bb4d8ad5c7aea4c`
  * `runtime_boot.sh`: `be15e34c0d619917292771193175a1fb0c127809bcd7be07d1d272cc03a95636`
  * `CrealityPrint/manage.py`: `a8a39255f8b6255d7c3bb731a50e017e2c5f9ad8f9986cd865e5226e74af8c5a`
* Health supervisor was restarted and correctly reported **`healthy: false`**
  after restart while slot 2 was still halted:
  `slot 2: Klipper not ready: Include file '/mnt/UDISK//printer_config2/timelapse.cfg' does not exist`.
* `cxgunicorn` was restarted through `/etc/init.d/cxgunicorn restart` to
  load the wrapper; HTTP 8004 returned 200.

### Slot 2 recovery and original BootGuide workflow

1. Direct helper transaction (10:40:39Z) installed missing `timelapse.cfg`,
   preserved `printer.cfg` bytes, and passed real Klipper v0.14 validation
   (`ok: true`, warnings `[]`). Backup:
   `bootguide-backups/20261227T104039Z-printer_config2-17591`.
2. The printer MCU was reconnected by the user; `/dev/serial/by-id/` then had
   `usb_serial_2 -> ../../ttyUSB0` (`1a86:7523`).
3. **Fresh-helper original BootGuide test** (10:48:02Z, backup
   `fresh-slot2-before-bootguide-20261227T104802Z`): all three slot helpers
   were removed. Original `POST /files/` `copy_file` for
   `printer-Ender3s1plus-401.cfg` → slot 2 returned HTTP 200
   `{"code":"0000","msg":"success","data":null}`; the middleware installed
   the full closure, backed it up (`bootguide-backups/20261227T104803Z-printer_config2-16875`)
   and validated with the live release Klipper v0.14 loader.
4. After the final transactional middleware update, the same fresh-helper
   test was repeated at 10:55:33Z:
   * response `0000`; helpers restored to stock hashes;
   * `bootguide-middleware-last.json` records `changed:
     ["cx_gmcro.cfg","cx_printer.cfg","timelapse.cfg"]`, `ok: true`,
     `validation.engine: klipper-v0.14+c9559fa`, warnings `[]`;
     backup `bootguide-backups/20261227T105534Z-printer_config2-24804`.
5. Original
   `GET /settings/machine_info/?method=restart_klipper_and_mcu` returned
   `{"code":"0000","msg":"success","data":null}` (HTTP 200, 1.06 s).
   Polls then reached `klippy_connected: true`, Klipper `ready`,
   `Printer is ready`; `temperature_store` returned 200; `print_stats` was
   `standby` with zero duration/filament. MCU version/kconfig and
   `Configured MCU 'mcu'` seen in `klippy.log`.
6. Final health sample (11:02:27Z): `healthy: true`, `failure_streak: 0`,
   sample 296, current errors/klipper_errors `[]`. (`last_error` is the
   supervisor's retained previous message from the restart gap; current
   errors are empty.)
7. **Failed registration live test** (slot 3, 11:00:12Z): original
   `copy_file` for unsupported `printer-Ender-3V3SE.cfg` returned HTTP 200
   `code "4331"` with the vendor shape and `data.reason`; slot 3 file/path
   listing and all hashes were identical before/after; middleware state
   records `blocked: true`, `vendor_called: false`; slot 2 stayed `ready`
   and health `true`. No user data in slot 3 (`.moonraker.conf.bkp`,
   `cx_printer.cfg`, `moonraker.conf`, `moonraker_bak.conf`) changed.

## Tests

* `revival/tools/test_phase3j_bootguide_compat.py`: 21 tests (1 optional
  real-Klipper test skipped in the default environment), covering:
  all 62 presets/50 catalog models, manifest reproducibility, migrations
  line-preservation and hardware values, all four slots, nested recursive
  helper closure, failed-validation rollback, manual rollback, preserved
  user-customized helpers/G-code/config/user files, old empty timelapse
  upgrade, unsupported/laser fail-closed, custom config validation,
  middleware success/error/pre-copy rejection/vendor-write rollback, health
  error vs ready, and F103 64KiB geometry/Qt selector compatibility.
* Full tools suite: **174 tests OK**; routing proxy suite: **24 tests OK**
  (`artifacts/phase3j/final-suite-summary.json`).
* Real pinned Klipper v0.14 loader over all 49 ready/migrated catalog configs:
  **OK** (`artifacts/phase3j/real-klipper-catalog-test.log`).
* Builder/adapter pin hashes and F103 pins updated; BootGuide acceptance
  matrix regenerated with zero failures (50 models, 20 asset files, 2
  directories, only Ender-3 V3 SE blocked).

## Evidence index

All under `revival/artifacts/phase3j/`:

* `bootguide-compat-manifest.json` — 62/50 manifest.
* `stock-preset-validation.json`, `stock-presets.tar.gz` — validation input
  and self-contained stock snapshot for tests/rebuild.
* `f103_64k_upstream_investigation.json` — F103/upstream and Ender-3 V3 SE
  investigation + build manifest.
* `live/live-evidence.json`, `live/health-final.json`,
  `live/pre-deploy-backup-summary.json`, `live/pre-deploy-backup-manifest.json`,
  `live/idle-check.log`, `live/fresh-slot2-bootguide-copy.log`,
  `live/failed-registration-slot3.log`, `live/restart-validation-final.log`,
  `live/final-mcu-query.log`, `live/bootguide-slot-2.json`,
  `live/hotfix-initial-manifest.json`, `live/hotfix-final-manifest.json`,
  `live/health-error-state-after-restart.log`, `live/slot2-printer.cfg`.
* `artifacts/phase3f/bootguide-manifest.json`,
  `bootguide-acceptance.json`, `docs/PHASE3F_BOOTGUIDE_MATRIX.md` — updated
  builder/F103/generated assets evidence.

## Rollback notes

* Preferred full rollback: extract
  `/mnt/UDISK/sonicpad/recovery-backups/pre-bootguide-compat-20261227T102944Z.tar.gz`
  (verified archive above) and restore `files/usr/lib/sonicpad`,
  `files/usr/share/klipper-brain/...`, all four `printer_config*` trees and
  UI state; then restart `sonicpad-health` and `cxgunicorn`.
* Layer-only rollback: use the staged `phase3j_bootguide_hotfix.py rollback
  --root / --backup-root /mnt/UDISK/sonicpad/recovery-backups/bootguide-compat-hotfix-20261227`
  (initial backup restores pre-layer files; later `b`/`c` backups only contain
  intermediate compat module versions). Restart `cxgunicorn` and
  `sonicpad-health` afterwards.
* Per-slot compatibility transaction rollback:
  `/usr/bin/python3.7 -B /usr/lib/sonicpad/phase3j_bootguide_compat.py --root / --udisk /mnt/UDISK rollback --backup-dir <bootguide-backups/dir>`
  restores the helper/migration transaction's recorded files. Do not roll back
  slot 2's recovered state without the full backup/restart validated plan.
