# Phase 3K — Native Creality multi-printer restoration on RC7

Date: 2026-12-27. Target: live SonicPad `spad-d399` (`192.168.178.70`), RC7
runtime `1.0.6.54.27-rc7`, base rootfs `1.0.6.54.20`.

No batch-print execution, heating, motion, MCU flashing, factory reset or RC8
build was performed. All tests below were read-only, API-level guard tests
that never reached the vendor print launch, or USB bind/unbind plus the
original BootGuide restart endpoint.

## Confirmed symptom and exact regression

Symptom reported and reproduced on live RC7 before repair:

* Two printers were registered (`printer_1.yaml`, `printer_2.yaml` both named
  `Ender-3 S1 Plus`; `default_printer.yaml = 1`) but only USB1 had an MCU
  (`usb_serial_1 -> ttyUSB0`, `1a86:7523`). `usb_serial_2` was absent and
  port 7126 `/printer/info` was `error: mcu 'mcu': Unable to connect`.
* Vendor `GET /settings/multimachine/?method=get_multi_printer_info` still
  returned **both** printers with `status: 1` (idle/connected):
  `[{id:1,status:1},{id:2,status:1}]`.
* `printer1_stat` and `printer2_stat` both contained `1` after a full reboot,
  even though nothing was updating them.
* Fluidd (`http://192.168.178.70/`) did not show the registered printer list,
  because its printer selector calls a Moonraker endpoint that returned 404.

### Root cause 1 — stock Creality Moonraker endpoints were dropped in RC7

Stock `1.0.6.54.20` `usr/share/moonraker/moonraker/components/machine.py`
registers:

* `/machine/multi_machine` (line 152) → `_handle_multi_printer_info_request`;
* `/machine/get_machine_info` (line 156) → `_handle_get_machine_info_request`.

`/machine/multi_machine` builds the `multi_printer_info` array used by
Fluidd's "Printers" menu. Fluidd's stock bundle calls
`GET /machine/multi_machine` and renders each entry as
`USB<printer_id> <machine_name> <ip>:<moonraker_port> <status>`.

RC7 replaced the Creality-patched Moonraker with upstream v0.11.0+985c1d0.
That tree has **no** `components/printer_list.py` and its `machine.py` has
**no** `/machine/multi_machine` or `/machine/get_machine_info` handler. On
live RC7 both returned `404`. This is why Fluidd no longer listed the
registered printers. The paths were confirmed through nginx (`:80`,
`/machine/...` → `apiserver` 7125) and the RC7 routing proxy does not handle
`/machine/*`; our earlier routing-proxy change only reroutes builder/OTA
paths to 8005 and leaves ordinary API traffic (including `/machine/*`) on
the original direct Moonraker route.

### Root cause 2 — RC7 Klipper no longer writes the native status files

Stock Creality Klipper's `klippy.py` owns the multi-printer status contract
used by vendor `settings.models.MultiPrinterModule`:

* CLI `-I /tmp/printerN` (or `api_server_index`) identifies the slot
  (stock `klippy.py` lines 466-474; `1` is `/tmp/printer1`).
* At startup it creates missing `timelapse.cfg` (including per-slot path) and
  writes `0` to `/mnt/UDISK/.crealityprint/printer<N>_stat` (lines 468-483).
* On `reconnect` it writes `0` (lines 157, 329-330); on `printer_ready` writes
  `1` (lines 226, 324-326); on `invoke_shutdown` writes `0` (lines 349,
  320-322).
* Stock `extras/virtual_sdcard.py` writes `2` at print start (line 1475) and
  `1` at print exit (line 1450).

Stock vendor `MultiPrinterModule.get_multi_printer_info` reads exactly
`/mnt/UDISK/.crealityprint/printer<id>_stat` and maps `0=disconnected`,
`1=idle`, `2=printing`; it does **not** ask Moonraker/Klipper whether the
printer is actually connected. Stock `klippy_connection.py` additionally
notified the vendor backend via `record_log_to_remote_server`.

RC7's upstream Klipper v0.14 has none of these Creality patches; neither does
upstream Moonraker call the vendor backend on state changes. There was no
writer for `printer*_stat` on RC7. The files on UDISK remained at their last
stock value (`1`) across the full reboot, so **both registered printers were
reported as connected/idle forever**. This is the exact false-connected
regression, independent of Moonraker's actual Klipper state:

* port 7125: `klippy_state=ready`, config `/mnt/UDISK/printer_config/printer.cfg`;
* port 7126: `klippy_state=error`, config `/mnt/UDISK/printer_config2/printer.cfg`,
  `mcu 'mcu': Unable to connect`, no `/dev/serial/by-id/usb_serial_2`;
* yet both status files were `1` and vendor list returned both `status: 1`.

### Root cause 3 — previous BootGuide overlay deployment left a stale manifest

Our Phase 3J live hotfix changed the managed `health_supervisor.py` and
`runtime_boot.sh` through the merged overlay but did not refresh
`/usr/lib/sonicpad/overlay-managed/current/manifest.json`. On reboot before
this repair `runtime_boot.log` contained:

```
sonicpad-runtime: WARNING: overlay migration failed; previous managed files remain in effect
```

The ledgers were repaired by rebuilding the overlay desired manifest/payload
from the actual upper files (including the patched Moonraker init scripts)
and running the device's own `phase3h_overlay_migration.apply`. After the
verified reboot this repair's ledger reports `status=applied`, `changed=0`,
manifest SHA-256 `9d16545745cb818d7bb41ec0a4fe83224a7ccc51f27a4b395ff153c346f40798`,
and the overlay verify is `ok=True` with no conflicts. The previous BootGuide
health and boot hooks remain byte-identical.

### Root cause 4 — previous BootGuide middleware validated the wrong slot for canonical registration

Original BootGuide model list always supplies
`target_path=/mnt/UDISK/printer_config/printer.cfg`. Vendor `copy_file`
redirects that canonical target to the currently selected printer id from
`default_printer.yaml` and creates `printer_N.yaml` / `printerN_stat`
sidecars. The Phase 3J middleware derived the slot only from the literal
target path, so registering printer 3 (with `default_printer=3`) validated
slot 1 instead of the actual slot 3 and returned `0000` while slot 3 lacked
`timelapse.cfg`. The fix snapshots all four slot directories plus registry
files before the vendor call, resolves the actual changed/registered slot,
runs reconcile + real Klipper validation on that slot, and restores all
slots and registry sidecars on any failure. Live proof is recorded below.

## Restored native architecture (no replacement UI/system)

New files in `revival/tools/` and live `/usr/lib/sonicpad/`:

* `phase3k_multiprinter.py` — native registry/status model:
  * registry = `printer_{1..4}.yaml`, selected printer = `default_printer.yaml`;
  * expected serial per slot = `/dev/serial/by-id/usb_serial_{1..4}` (stock
    udev mapping) and must match `[mcu] serial` in that slot's `printer.cfg`;
  * slot identity requires the serial link to resolve to a unique tty;
  * live state probes all four Moonraker ports (7125-7128), verifies
    `config_file` equals the slot's own `printer.cfg`, requires
    `klippy_connected=true`, `klipper_state=ready`, and reads `print_stats`;
  * writes stock `printer<N>_stat`: `0` disconnected/error/not-ready/missing
    MCU, `1` ready+standby, `2` printing or paused; unregistered slots with
    stale stat files are removed;
  * a procd service `/etc/init.d/sonicpad-multiprinter` (`START=54`,
    `/etc/rc.d/S54sonicpad-multiprinter`) runs the daemon every 0.8 s and
    writes `0` at startup then live values, matching stock state semantics;
  * `--check-batch` validates all targets fail-closed. Included rules:
    float-range 1..4 IDs, no duplicates, registered, config serial matches
    expected serial, serial link exists and resolves, unique tty across
    targets, Klipper ready, `print_stats` standby/complete/cancelled (not
    printing/paused), and `printerN_stat == 1`. Any bad target blocks the
    entire batch;
  * Django middleware `SonicPadMultiPrinterSafetyMiddleware` wraps only
    `POST /settings/multimachine` with `method=multi_print`. It returns the
    existing vendor error shape `{code:"4331", msg, data:{reason,
    blocked_printers}}` before vendor execution on any failure; on success
    it calls the original vendor handler and returns its response unchanged.
* `phase3k_moonraker_compat.py` + `moonraker_compat/sitecustomize.py` —
  restores the two stock Moonraker endpoints in the upstream v0.11 runtime
  without modifying the verified RC7 release tree:
  * `/machine/multi_machine` returns
    `{"result":{"multi_printer_info":[...]}}` with stock fields
    (`printer_id`, `machine_name`, `total_print_time`, `touch_status`,
    `machine_type`, `ip`, `moonraker_port`, `fluidd_port`, `mainsail_port`,
    `printer_image_path`, `status`, `is_img_touch`, plus `status_reason`).
    `status` is derived from the live identity/probe evaluation above, not
    blindly from a stale file; `fluidd_port` preserves stock mapping
    (80 for slot 1, 8010+id for others); `printer_list.py` is the stock
    1.0.6.54.20 data file for model images/`is_img_touch`;
  * `/machine/get_machine_info` returns the stock screen/machine fields
    (`printer_type`, `machine_size`, `machine_name`, `machine_version`,
    `local_size`, `mac_addr`, `mac_addr_wifi`, `serial_number`,
    `up_right_now_time_str`, `printer_image_path`, `complie_time`,
    `chip_type`, `printer_name`, `shapre_calibrate_type`, `use_time`);
  * `sitecustomize.py` first executes the original RC7 clock guard, then
    installs an import hook patching `moonraker.components.machine.Machine`
    at load and registering the two endpoints. It leaves the RC7 release
    files untouched. All four `moonraker_service` init scripts received one
    `PYTHONPATH=/usr/lib/sonicpad/moonraker_compat:$CURRENT/site/guard:...`
    prefix; their RC4 slot-A legacy guard is preserved. `moonraker-compat.log`
    shows all four PIDs loaded the patch after reboot.
* `phase3k_multiprinter_hotfix.py` — build/install/verify/rollback:
  * live apply backs up every touched file and the entire previous
    overlay-managed current directory/ledger; atomically writes modules,
    init script, rc.d link; patches the four Moonraker inits; refreshes
    overlay manifest/payload and calls the device migrator; rollback is
    implemented and unit-tested.
  * build-time `install_rootfs(tree)` is also called from
    `phase3h_rc7_boot.install` **before** `overlay.write_manifest`, so future
    RC7 rootfs builds carry the adaptive endpoints, status service and
    baseline init changes as the verified overlay desired payload.
* `phase3j_bootguide_compat.py` — canonical-target middleware fix:
  * all-slot + registry snapshot (`master_snapshot` / `restore_master_snapshot`);
  * `resolve_actual_slot` compares pre/post files and registry, honors the
    selected printer before the request and vendor redirects, records
    `requested_slot` vs `slot` in `bootguide-middleware-last.json`;
  * failure restores all slot files and `printer_N.yaml` / `printerN_stat`
    registry sidecars; success returns vendor `0000` unchanged.

`manage.py` wrapper now appends both the original BootGuide config
middleware and the batch safety middleware after vendor `CryptoResponse`.
Final live `manage.py` SHA-256 `75d66c209a4282e611529840935035df4f9c548c287035f373e7d6037d00c365`.

## Live verification

### Independent slot, serial and port mapping

Native mappings (stock udev `lib/udev/rules.d/60-serial.rules` and all
`printer_config*/moonraker.conf` / init scripts):

| slot | USB serial link | Moonraker port | Fluidd port |
|---|---|---|---|
| 1 | `/dev/serial/by-id/usb_serial_1` | 7125 | 80 |
| 2 | `/dev/serial/by-id/usb_serial_2` | 7126 | 8012 |
| 3 | `/dev/serial/by-id/usb_serial_3` | 7127 | 8013 |
| 4 | `/dev/serial/by-id/usb_serial_4` | 7128 | 8014 |

Live evidence after reboot (only USB1 printer physically connected):

* `/dev/serial/by-id/`: `usb_serial_1 -> ../../ttyUSB0` (USB `1a86:7523` on
  hub port `1-1.3`); no `usb_serial_2/3/4`.
* 7125: `klippy_connected=true`, `klippy_state=ready`,
  `state=ready`, `config_file=/mnt/UDISK//printer_config/printer.cfg`.
  `printer1_stat=1`.
* 7126: `klippy_state=error`, `state=error`,
  `mcu 'mcu': Unable to connect`,
  `config_file=/mnt/UDISK//printer_config2/printer.cfg`. `printer2_stat=0`.
  Slot is registered and still present in both vendor and Fluidd lists with
  `status=0` and `status_reason="USB serial link is absent: /dev/serial/by-id/usb_serial_2"`.
* 7127/7128: `klippy_state=disconnected`, no printer config, not registered;
  they do not appear in vendor/Fluidd lists and have no `printer3_stat` /
  `printer4_stat`.
* WebSocket JSON-RPC directly on 7125/7126 returned the correct
  `config_file` and `state` per port (7125 ready, 7126 error); 7127/7128
  reported `klippy_connected=false`. JSON-RPC `server.info` on 7126 is
  `klippy_state=error` while vendor status is `0`.
* Unit tests exercise all four slots with independent HTTP servers and four
  distinct ttys: duplicate tty, wrong serial/config, wrong port config,
  unregistered slot, offline Klipper, boot status `0`, idle `1`, printing/
  paused `2`, disconnect `0`, reconnect `1`.

Physical multi-MCU identity for USB2–USB4 could not be exercised live because
only one printer MCU was physically attached during this session. The live
check proves the attached MCU is tied to USB1/7125; a registered but absent
USB2 stays visible and disconnected; 7127/7128 are cleanly disconnected; and
the four-slot identity/routing rules are covered by deterministic tests. No
claim is made that a second physical MCU was validated.

### Registration, deletion and switching

Using the original vendor/Qt APIs through nginx `:80` (not a replacement):

1. **Scratch registration on slot 3** (`set_current_printer 3`, then original
   BootGuide `copy_file` canonical target with Ender-3 S1 Plus preset):
   after the canonical-target fix, response `0000`; the middleware resolved
   actual slot 3, installed its missing `timelapse.cfg`, validated
   `/mnt/UDISK/printer_config3/printer.cfg` with the live pinned Klipper
   v0.14 loader (`ok=true`, warnings `[]`), and recorded `requested_slot=1`,
   `slot=3`, changed slot 3. `printer_3.yaml` became
   `name: Ender-3 S1 Plus...`; vendor list and Fluidd both returned three
   rows `(1,1),(2,0),(3,0)`; `get_add_printer_id` returned only slot 4.
   Before the fix (`08a-canonical-registration-before-fix.log`), a canonical
   copy with `default_printer=3` returned success while the old middleware
   recorded `slot_dir: /mnt/UDISK/printer_config` (slot 1), validated slot 1,
   and left the actually written slot 3 without timelapse — exact proof of
   the redirect bug.
2. **Deletion** (`POST /settings/multimachine` `delete_printer_id 3`):
   response `0000`; `printer_3.yaml` became `{}`, `default_printer.yaml`
   reverted to 1, `printer3_stat` removed, vendor/Fluidd lists returned
   `(1,1),(2,0)`, `get_add_printer_id` listed both 3 and 4 again.
3. **Switching** (`set_current_printer 2` then `1`):
   `0000` both times; `default_printer.yaml` changed 1→2→1; vendor
   `get_current_printer` reported `(2, status 0)` for offline slot 2 and
   `(1, status 1)` for slot 1. `get_multi_printer_info` stayed accurate.
4. **Failed registration rollback**: selecting slot 4 and posting an invalid
   canonical copy returned `4331` with the real Klipper v0.14 error
   (`Option 'max_velocity' in section 'printer' must be specified`); slot 4
   files and `printer_4.yaml` were byte-identical before/after; middleware
   recorded `vendor_rollback=true`, `default_printer_before=4`,
   `slot=4`; current printer was restored to 1 afterwards.
5. Scratch slot 3 files and `printer_3.yaml`/status were restored from the
   pre-test scratch backup (`bootguide-backups/scratch-slot3-registration-20261227T141246Z`)
   after the tests. Final registry is the original two registered printers,
   `default_printer=1`, `printer_3/4={}`, `printer3_stat` absent.

### USB disconnect / reconnect

`01-idle-check` showed no print jobs (`busy_slots=[]`), both configured
printers `print_stats=standby`, no trial/restart pending.

USB device `1-1.3` (the only printer MCU, slot 1) was unbound via the USB
driver, then re-bound (no physical plug/unplug; same software path as a
USB removal):

* immediately after unbind: `/dev/serial/by-id` empty; `printer1_stat=0`;
  vendor and Fluidd lists both `[(1,0),(2,0)]` (registered slot 1 remains
  visible, now disconnected). Klipper initially still reported `ready`
  briefly (upstream Klipper does not notice serial loss until read/write);
  the daemon's identity check (missing serial link) already forced status 0,
  so the UI never showed false connected.
* after bind: Klipper reported `shutdown`/`Lost communication with MCU`;
  status stayed 0; original
  `GET /settings/machine_info/?method=restart_klipper_and_mcu` returned
  `0000`; within 8 s Klipper became `ready`, `printer1_stat` became 1,
  vendor/Fluidd lists returned `[(1,1),(2,0)]`.

### Reboot persistence

Full `sync; reboot` at ~14:28 UTC; after approximately 202 s uptime
(`14:32:15Z`) the device was back with:

* `/mnt/UDISK/sonicpad/current -> releases/rc7`;
* overlay ledger `status=applied`, manifest
  `9d16545745cb818d7bb41ec0a4fe83224a7ccc51f27a4b395ff153c346f40798`, no
  migration failure warning in `runtime_boot.log` after the repair;
* `phase3k_multiprinter.py daemon` running (PID 2186), four Moonraker PIDs
  (`2292,2297,2304,2311`) all logged `machine compat loaded ok=True`;
* `printer1_stat=1`, `printer2_stat=0`; registry unchanged; `usb_serial_1`
  only;
* vendor list `(1,1),(2,0)`; Fluidd `/machine/multi_machine` HTTP 200 with
  `(1,1,7125),(2,0,7126)`; native endpoint present on all four Moonraker
  ports; port 7128 `/machine/get_machine_info` HTTP 200 with
  `printer_type=Ender-3 S1 Plus`;
* health monitor `healthy=false`, `errors=["slot 2: Klipper not ready:
  mcu 'mcu': Unable to connect"]` — correctly reports the configured offline
  printer as not healthy rather than healthy; this is the preserved Phase 3J
  requirement.

Ledger `changed=0` after reboot; post-reboot `overlay-migration.json`
completed at `13:28:36Z` (the apply during repair; on reboot the ledger was
already `applied` and verification passed).

### Browser-level Fluidd evidence

Headless Chromium (Playwright using installed Chromium 1228) loaded the real
Fluidd page `http://192.168.178.70/` (HTTP 200, title
`Creality sonic pad | Dashboard`, 1920×1080):

* page requests included `http://192.168.178.70/machine/multi_machine` →
  HTTP 200 with native `result.multi_printer_info` containing both registered
  printers;
* opening the top-bar "more" / printer menu produced visible text:
  ```
  Printers
  DEVICES MANAGE
  USB1  Ender-3 S1 Plus
  http://192.168.178.70:7125
  Idle
  SWITCH
  USB2  Ender-3 S1 Plus
  http://192.168.178.70:7126
  SWITCH
  Add printer
  ```
  USB1 shows `Idle`; USB2 is visible with its correct port and `SWITCH`
  action but **no** `Idle` label (status 0 is hidden by stock Fluidd
  template). The current dashboard showed `IDLE` for slot 1.
* Evidence: `artifacts/phase3k/live/browser-fluidd-evidence.json`,
  `browser-fluidd-load.log`, `fluidd-printer-menu-final.png`,
  `fluidd-printer-menu-first.png`, `fluidd-dashboard.png`.

**Test incident disclosure:** during the first manual exploration of the
Fluidd header controls, a probe clicked header buttons sequentially; button 0
is `Klippy: Shutdown`. This sent a webhooks shutdown to slot 1 (no print,
heating or motion command). Slot 1 entered `shutdown`;
`GET /settings/machine_info/?method=restart_klipper_and_mcu` returned `0000`
and Klipper returned to `ready` within 8 s. All later browser checks clicked
only the verified printer-menu coordinate and did not click any other
control. Final live state confirms slot 1 `ready`. This was an automated
test side effect, not a product regression; no persistent state changed.

### Batch Printing safety (no batch print executed)

Live POSTs to `/settings/multimachine` (both direct `:8004` and via nginx
`:80`) with `method=multi_print` and a non-existent G-code path:

| target IDs | response | vendor called | state |
|---|---|---|---|
| `[2]` (registered, offline) | HTTP 200, `code=4331`, reason `USB2/printer 2: USB serial link is absent: /dev/serial/by-id/usb_serial_2` | false | nothing written |
| `[1,2]` mixed | `4331`, blocked list `[2]` | false | whole batch rejected; idle slot 1 not launched alone |
| `[3]` unregistered | `4331`, reason `USB3/printer 3: not registered` | false | nothing written |

Before/after snapshots of `print_batch_ids.yaml`, `print_batch_dict.yaml`,
`print_tasks_queue.yaml`, `print_tasks_queue_detail.yaml`,
`print_current_task_detail.yaml`, `print_finish_batch_detail.yaml`,
`print_cancel_batch_detail.yaml`, stat files and slot 1 `print_stats`
(`standby`, `filename=""`, durations 0) were identical.
`multiprinter-batch-last.json` records `vendor_called=false` and
`ok=false`; `get_multi_printer_info` status filter yields idle candidates
`[1]` only. No actual batch print was launched (forbidden); the guarded
positive path is covered with fake HTTP slot servers in
`test_phase3k_multiprinter.BatchGuardTests` where the stub vendor handler
returns `0000` only after all checks pass.

## Preserved previous fixes

* BootGuide compatibility layer unchanged at final live hashes except the
  canonical-registration middleware fix
  (`56535ccf3728d3041ed78e8e81dd96f6303dcd880872f015753eda0fe4ffdb83`);
  slot 2 config/helpers remain at their recovered hashes
  (`printer.cfg 707ea2ed…`, `timelapse.cfg 932de292…`, `cx_printer.cfg
  7814e00e…`, `cx_gmcro.cfg 1cf6e5e0…`).
* Health monitor still fails on Klipper error (`healthy=false` with slot 2
  offline) and would be true only when all configured Klippers are ready; it
  is not forced true by the multiprinter daemon.
* RC7 release tree untouched (no release files edited); overlay ledger
  refreshed to the actual verified payload; no RC8 build.
* `routing_proxy` unchanged; it still forwards ordinary `/machine`,
  `/settings`, `/files` traffic appropriately (nginx sends `/settings`,
  `/files`, `/time_lapse`, `/control`, `/model`, `/slice` to 8005 and
  `/machine|server|printer|api|access` directly to 7125-7128 via per-port
  upstreams).

## Tests and evidence index

* Full tools suite: **193 tests OK (skipped=1)**; routing proxy **24 OK**
  (`artifacts/phase3k/live/final-suite-summary.json`).
* Real pinned Klipper v0.14 loader over all 49 ready/migrated catalog presets:
  **OK** (`artifacts/phase3j/real-klipper-catalog-test.log`).
* New regression tests:
  * `revival/tools/test_phase3k_multiprinter.py` — registry/status, native
    JSON payload shapes, four-slot/port mapping, status file semantics,
    batch fail-closed cases, Django guard middleware, Moonraker import hook,
    init script patching, apply/verify/rollback, overlay refresh, build-time
    rootfs install;
  * `revival/tools/test_phase3j_bootguide_compat.py` — added canonical
    target redirect + registry rollback regression.
* `artifacts/phase3k/live/` contains all logs and structured evidence:
  * `01-idle-check.log`, `02-pre-repair-backup-summary.json`,
    `02-pre-repair-backup-manifest.json`,
    `03-activate-services.log` (initial endpoints/status),
    `07-scratch-copy-noncanonical-path.log`,
    `08a-canonical-registration-before-fix.log`,
    `04-api-fluidd-ws.log`, `05-batch-guard.log`,
    `06-usb-disconnect-reconnect.log`, `07-register-scratch-probe.log`,
    `08-canonical-registration-after-fix.log`, `09-delete-scratch-3.log`,
    `10-failed-canonical-registration-rollback.log`,
    `11-post-reboot-validate.log`, `12-final-live-check.log`,
    `13-structured-live-evidence.json`,
    `browser-fluidd-evidence.json`, `browser-fluidd-load.log`,
    `browser-menu-discovery-first.log`, `fluidd-*.png`,
    `hotfix-*.json`, `overlay-migration-ledger.json`,
    `overlay-managed-manifest.json`, `multiprinter-status.json/.log`,
    `moonraker-compat.log`, `multiprinter-batch-last.json`,
    `bootguide-middleware-last.json`, `health-final.json`.
* No full backup archive committed (30 MB); it remains on device and its
  locally downloaded copy was verified byte-identical:
  `/mnt/UDISK/sonicpad/recovery-backups/pre-multiprinter-fix-20261227T131444Z.tar.gz`
  bytes `30,362,099`, SHA-256
  `a29b4abbcf9c947aa26cc829346aa82ff14365db7d8b408c8a4081564cd1aab0`;
  697 file records, manifest SHA-256
  `92f0dd05d23a320bbc4bbd6fcf4281cfec9b9fb02107b618bee0ca41ab80fa9b`.
  Seven non-regular/special files (sockets/FIFOs/etc.) were skipped; all regular
  data files were captured. On-device hotfix backups:
  `multiprinter-hotfix-20261227`,
  `multiprinter-hotfix-20261227b`, `bootguide-middleware-fix-20261227`.

## Rollback

* Full pre-repair restore: extract
  `/mnt/UDISK/sonicpad/recovery-backups/pre-multiprinter-fix-20261227T131444Z.tar.gz`
  and restore `files/usr/lib/sonicpad`, `files/overlay/upper`,
  `files/mnt/UDISK/.crealityprint`, `files/mnt/UDISK/sonicpad/state`,
  printer config trees and init/rc.d from the manifest; reboot.
* Layer rollback: run the staged
  `phase3k_multiprinter_hotfix.py rollback --root / --backup-root
  /mnt/UDISK/sonicpad/recovery-backups/multiprinter-hotfix-20261227`
  then restore the later `-b` backup if needed. It restores the four
  Moonraker init scripts, removes added compat files/init/rc.d, restores
  overlay-managed payload/ledger and `manage.py`. Restart `cxgunicorn`,
  `sonicpad-multiprinter` is removed, and restart the Moonraker services.
* BootGuide canonical middleware rollback: backup copy of the pre-fix module
  at `/mnt/UDISK/sonicpad/recovery-backups/bootguide-middleware-fix-20261227/phase3j_bootguide_compat.py`
  (SHA-256 `f8a901740040de8d8e02c0ea82e76ce5e7266f914442f5823df556044f668a5e`);
  restore to `/usr/lib/sonicpad/phase3j_bootguide_compat.py` and restart
  `cxgunicorn`.
