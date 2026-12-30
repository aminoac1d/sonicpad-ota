# Phase 3N-B — RC8 post-flash acceptance audit

**Date:** 2026-12-30/2026-12-31 (UTC; live device sampled 23:05–23:39Z)

**Candidate base commit:** `bbe766869a285cf62833e908c56325de9d9d866c`

**Target:** SonicPad `spad-d399` (`192.168.178.70`)

**Mode:** strictly read-only post-flash audit. No write, flash, upload, POST,
service restart, configuration change or reboot was performed.

## Verdict: **NO-GO**

RC8 rootfs is physically active on **slot A**, and the RC8 release tree itself
verifies, but **RC8 acceptance fails**: the RC8 runtime trial was rejected and
rolled back to `releases/rc7`; the RC8 overlay migration never took effect
(the old RC7 upper manifest and payload shadow the lower RC8 manifest); the
effective health/Qt/runtime/compatibility files are stale upper copies; all
four Moonraker instances and Klipper/builder/routing-proxy are down; health is
unhealthy with a continuously growing failure streak and `restart_pending`; and
the failure persisted for the entire 15-minute stability window.

**Do not repeat flashing or restart services without owner review and a
separately approved recovery plan.** The device was left untouched in this
failed-but-stable state.

## Check summary

| Check | Result | Key evidence |
|---|---|---|
| Active slot A | **PASS** | `root=/dev/mmcblk0p7`; `fw_printenv` `boot_partition=bootA`, `root_partition=rootfsA`, `systemAB_next=A`, `swu_version=1.0.6.54.28`; `/etc/sonicpad-release` `rootfs=1.0.6.54.28-rc8`; slot A valid SquashFS (`490,519,000 B`), slot B valid RC7 SquashFS (`490,404,003 B`). |
| RC8 runtime activation | **FAIL** | `current=releases/rc7`, `previous=releases/rc4`; rc8 trial **rejected/rolled back** at `2026-12-30T23:05:52Z`; `runtime-ready` = `release=releases/rc7`, `seed_version=rc8`; `.phase3-restart-pending` = `restart_failed:1`. `rc8`, `rc7`, `rc4`, `rc6` release trees all verify OK. |
| Overlay migration | **FAIL** | Lower RC8 manifest `866b3c71…` is shadowed by upper/merged RC7 manifest `9d165457…`; live ledger remains RC7 `applied`, `changed=0`; **7/18 managed effective files differ from RC8 desired**, plus extra old Phase3K upper shadows. |
| Health | **FAIL** | `healthy=false`; `failure_streak` 107→437 during audit; `unknown_slots=[2]`; `safe_to_restart=false`; `trial_result=restart_pending`; `restart_retry_result=deferred`; all service freshness counts 0. |
| All four Moonraker instances | **FAIL** | Ports 7125–7128 connection-refused in every check and in **0/31** stability samples; no `moonraker.py` processes. |
| Klipper/MCU connectivity | **FAIL** | USB link `/dev/serial/by-id/usb_serial_2 -> ../../ttyUSB0` and `klipper_mcu -r` exist; last RC8 trial log loaded/configured MCU (`155` commands), but **no Klipper process/UDS or Moonraker is running now**. |
| OTA isolation | **FAIL** (runtime); static PASS | Marker `ac052842…`, hosts `448aaab2…`, init script `1383dc4c…`, release proxy `55b115cd…` and all three ThingsBoard module hashes match RC8 expected values. Routing-proxy/builder are not running; ports 8005/8070 refused. |
| History | **FAIL** (API) | History APIs unreachable because Moonraker is down. SQLite databases retained with `5/5/0/0` `job_history` rows for slots 1–4. |
| Compatibility modules | **FAIL** | Effective `health_supervisor.py` `e9f718c7…` (expected `ea36cff5…`), Qt adapter `1538e6a1…` (expected `01f2075b…`), `runtime_boot.sh` `be15e34c…` (expected `5b5f081f…`), `phase3k_multiprinter.py` `6594ac9a…` (expected `1ecb4424…`), `moonraker_compat/sitecustomize.py` `123304d8…` (expected `0ee6a320…`). Effective Klipper init scripts omit `/usr/lib/sonicpad/klipper_compat`; no `klipper-compat-slot*.json` status files exist; `phase3m` log lines = 0. |
| Original UI APIs | **FAIL** | Static root page HTTP 200 in 31/31 samples, but every `/machine/*` and `/settings/*` route through nginx returned **HTTP 502**. Direct backend `:8004` returns `code 0000` for some vendor GETs but reports printer 2 `status=0` (disconnected) and cannot serve Moonraker/Fluidd endpoints. |
| 15-minute stability | **FAIL** | 31 samples over 900 s (`23:14:01Z–23:29:01Z`): 0/31 rc8 active, 0/31 health true, 0/31 Moonraker ports up, 31/31 `restart_pending`, failure streak 137→317; UDISK free ≥ 4,618,534,912 bytes. |

## Active slot and rootfs

The stock SWU install clearly updated the inactive slot and booted it:

- `/proc/cmdline`: `root=/dev/mmcblk0p7` (slot A, `rootfsA`).
- `fw_printenv`: `boot_partition=bootA`, `root_partition=rootfsA`,
  `systemAB_next=A`, `swu_version=1.0.6.54.28`.
- `/etc/sonicpad-release` (and `/rom/etc/sonicpad-release`):
  `rootfs=1.0.6.54.28-rc8`, `runtime=rc8`, `base=1.0.6.54.20`.
- Slot A SquashFS: `magic=hsqs`, `bytes_used=490519000`,
  `mkfs_time=1798607652`, valid.
- Slot B SquashFS: `magic=hsqs`, `bytes_used=490404003`,
  `mkfs_time=1798247003`, valid RC7 baseline.

Evidence: `revival/artifacts/phase3n-b/slot-audit.json`.

## Runtime activation failure

`runtime_boot.log` records RC8 seed/verify success, `activated-trial` for
`rc8` (previous `rc7`, manifest `cbcc2c3141e5…`), and
`runtime release ready: releases/rc8`. However:

- `.phase3-activation-rejected` records rc8 rejection at
  `2026-12-30T23:05:52Z`, fallback `rc7`, reason `runtime trial rolled back`.
- `current -> releases/rc7`; `previous -> releases/rc4`;
  `runtime-ready` says `release=releases/rc7`, `seed_version=rc8`.
- `.phase3-restart-pending` records `current=rc7`, `reason=restart_failed:1`,
  requested `2026-12-30T23:06:13Z`.
- The latest `service_control.log` entry started at `23:05:52Z`; it stopped
  all listed services (`rc=0` for each) but failed its stop watchdog with
  `services did not stop within 20s`, returning before starting any service
  and producing the restart-pending marker.
- Health then reports `trial_result=restart_pending` and
  `restart_retry_result=deferred` because the printer/service state is unknown
  (`unknown_slots=[2]`) while services are stopped.

`releases/rc8` itself verifies (`phase3_release.verify` read-only, bytecode
disabled); the failure is activation/rollback/restart, not a corrupt rc8
release tree.

Evidence: `runtime-activation-audit.json`, `health-audit.json`.

## Overlay migration failure and compatibility drift

The RC8 lower rootfs contains the intended manifest:
`/rom/usr/lib/sonicpad/overlay-managed/current/manifest.json` =
`866b3c71292d28c64185cbc5a3cade33c5c9d04ab5ae771fe3fb7899324a2d68`
(RC8, 18 managed files).

But the merged/effective manifest is still the RC7 manifest, because
`/overlay/upper/usr/lib/sonicpad/overlay-managed/current/manifest.json`
contains the old RC7 file and shadows the lower RC8 file:

- `/usr/lib/sonicpad/overlay-managed/current/manifest.json` =
  `9d16545745cb818d7bb41ec0a4fe83224a7ccc51f27a4b395ff153c346f40798`
  (`rootfs_version=1.0.6.54.27-rc7`, `runtime_version=rc7`).
- Live `overlay-migration.json` is still the RC7 ledger:
  `status=applied`, `changed=0`, `manifest_sha256=9d165457…`,
  `rootfs_version=1.0.6.54.27-rc7`, `runtime_version=rc7`, dated
  `2026-12-27T13:28:36Z`. Its 18 rows all say `already-current`.
- The RC8 migrator reads the merged manifest path, sees its own old RC7
  manifest and ledger as already applied, and exits successfully without
  installing the RC8 manifest/payload.

Effective managed files that differ from RC8 desired (7 of 18):

| File | Effective merged | Lower RC8/expected |
|---|---|---|
| `etc/init.d/klipper_service` | `8bdccab9…` | `1002b83e…` |
| `etc/init.d/klipper_service.2` | `6733cbbf…` | `f34d12aa…` |
| `etc/init.d/klipper_service.3` | `f7064620…` | `e053937f…` |
| `etc/init.d/klipper_service.4` | `da603d23…` | `0c9583ef…` |
| `usr/lib/sonicpad/health_supervisor.py` | `e9f718c7…` | `ea36cff5…` |
| `usr/lib/sonicpad/phase3f_qt_bridge_compat.py` | `1538e6a1…` | `01f2075b…` |
| `usr/lib/sonicpad/runtime_boot.sh` | `be15e34c…` | `5b5f081f…` |

Additional old upper (non-managed) shadows:

- `usr/lib/sonicpad/phase3k_multiprinter.py`: effective `6594ac9a…`,
  expected RC8 `1ecb4424…`.
- `usr/lib/sonicpad/moonraker_compat/sitecustomize.py`: effective
  `123304d8…`, expected RC8 `0ee6a320…`.
- `usr/lib/sonicpad/klipper_compat/*` files are present in the lower RC8
  tree, but effective `etc/init.d/klipper_service*` scripts lack the
  `/usr/lib/sonicpad/klipper_compat` `PYTHONPATH` prefix (lower RC8 has it).
  No `/mnt/UDISK/sonicpad/state/klipper-compat-slot*.json` files exist, and
  live Klipper/Moonraker logs contain 0 `phase3m` lines. The effective
  `moonraker-compat.log` shows the Phase3K machine compat loaded, not the RC8
  Phase3M.2 history/list_objs layer.

This also explains why the printer initially came up under the RC8 trial but
the acceptance state is not a valid RC8 merged image: the effective runtime
is an RC7/Phase3K upper overlay over an RC8 lower rootfs.

Evidence: `overlay-audit.json`, `compatibility-audit.json`.

## Health, services, MCU and history

- Health at audit start (`23:11:29Z`): `healthy=false`,
  `failure_streak=107`, `sample_count=107`, `unknown_slots=[2]`.
- Health at audit end (`23:38:59Z`): `healthy=false`,
  `failure_streak=437`, `sample_count=437`, `trial_result=restart_pending`,
  `restart_pending=true`, `restart_retry_result=deferred`.
- Every freshness probe is zero: `builder=0`, `klipper_slot_2=0`,
  `moonraker_slot_1..4=0`, `proxy=0`. `moonraker=false`, `builder=false`,
  `proxy=false`.
- Only these relevant processes remain: health supervisor (1),
  `phase3k_multiprinter` (1), `klipper_mcu -r` (1), nginx master+worker (2),
  Django runserver instances (3), gunicorn (1), passive
  `swupdate-progress -w` (1). No `klippy.py`, `moonraker.py`, builder or
  routing-proxy process exists.
- The registered printer slot 2 has a physical USB MCU link
  (`usb_serial_2 -> ../../ttyUSB0`) and the `klipper_mcu` host process is
  present. The last RC8 trial log shows the MCU was loaded/configured
  (`155` commands, `v0.14.0+c9559fa-20261224_215947-spad-d399`) and Moonraker
  reported `Klippy ready` at `23:05:32Z`; services were then stopped by the
  failed rollback restart. Current Klipper/MCU connectivity is therefore
  **not verifiable**.
- All four Moonraker ports (7125, 7126, 7127, 7128) are closed; direct
  `/server/info` and history calls are connection-refused. The four
  Moonraker SQLite databases remain present with `5/5/0/0` `job_history` rows
  for slots 1–4, respectively.

Evidence: `health-audit.json`, `moonraker-history-audit.json`,
`klipper-mcu-audit.json`.

## OTA isolation and original UI APIs

The **static** OTA policy in the effective files matches RC8 expected hashes:

- `/etc/sonicpad-ota-isolation.json` = `ac052842…`; `/etc/hosts` =
  `448aaab2…`; `/etc/init.d/sonicpad-routing-proxy` = `1383dc4c…`;
  release `routing_proxy.py` = `55b115cd…` (one `--ota-isolation` marker in
  the module, two flag occurrences in the init script); the three
  `*cxthingsboard.cpython-37.so` module hashes match the RC8 manifest.
- However routing-proxy and builder are **not running**: health proxy/builder
  flags are false, ports 8005/8070 are refused, and no routing-proxy process
  exists. Fail-closed OTA enforcement is therefore not active.

Original UI:

- nginx serves `/` with HTTP 200 (static page; 31/31 stability samples).
- Every tested API route through nginx returns **HTTP 502**:
  `/machine/multi_machine`, `/machine/get_machine_info`,
  `/settings/multimachine/?method=get_multi_printer_info`,
  `/settings/multimachine/?method=get_current_printer`,
  `/settings/machine_info/?method=get_printer_category`,
  `/settings/machine_info/?method=get_machine_info`,
  `/settings/machine_info/?method=get_brain_info`,
  `/settings/machine_info/?method=printer_usb_inserted_status`.
- Direct backend port 8004 still answers some vendor GETs with
  `code=0000` (multi-printer/current-printer/machine-info/category;
  `machine_version=V1.0.6.54.28`), but reports registered printer 2
  `status=0` (disconnected). It cannot provide the Moonraker/Fluidd
  `/machine/*` endpoints while Moonraker/proxy are down.

Evidence: `ota-isolation-audit.json`, `original-ui-api-audit.json`.

## 15-minute stability monitoring

Read-only sampling ran every 30 s from `2026-12-30T23:14:01Z` to
`23:29:01Z` (31 samples, planned 900 s; total wall 911 s).

| Metric | Result |
|---|---|
| `current == releases/rc8` | **0/31** samples (always `releases/rc7`) |
| `healthy == true` | **0/31** samples |
| All four Moonraker ports available | **0/31** samples |
| `restart_pending == true` | **31/31** samples |
| `failure_streak` | 137 → 317 (monotonic increase) |
| nginx static `/` HTTP 200 | 31/31 samples |
| nginx `/machine/multi_machine` HTTP 200 | 0/31 samples (HTTP 502) |
| Process counts | Stable: no Klipper/Moonraker/builder/proxy; health/multiprinter/klipper_mcu/nginx/Django/gunicorn/swupdate-progress remain |
| Serial link | `usb_serial_2` present in all samples |
| UDISK free (minimum) | 4,618,534,912 bytes |

There was no device crash or reboot during the window (uptime advanced
continuously from 762.38 s to 1662.38 s), but the failed state never
self-recovered.

Evidence: `stability/stability-samples.jsonl`,
`stability/stability-summary.json`.

## Root-cause findings and required follow-up

1. **Overlay migration bootstrap defect (P0 acceptance blocker):** the upper
   RC7 `overlay-managed/current/manifest.json` and payload shadow the lower
   RC8 manifest inside the merged root, so the migrator reads the old manifest
   and marks it already applied. The RC8 lower payload is never installed.
   A corrected release must ensure the new lower manifest is selected (or
   migrate/update the upper overlay-managed directory) before the migration
   decision, and must account for non-managed Phase3K upper helper files
   (`phase3k_multiprinter.py`, `moonraker_compat/sitecustomize.py`).
2. **Compatibility/loader mismatch (P0):** because the old upper init scripts
   remain effective, the RC8 `klipper_compat` prefix is not present in
   `klipper_service*`; no Klipper compat status is written and Phase3M/3M.2
   modules are not loaded. RC8 health/Qt/runtime_boot are also shadowed.
3. **Rollback restart failure (P0):** `service_control` stopped all services,
   timed out waiting for the stopped state, and returned before starting any
   service; `restart_pending` retries are deferred because the stopped
   services make slot 2 unknown. This turns a trial rollback into a
   persistent service outage.
4. **Acceptance consequence:** the device is **NO-GO**. Do not repeat
   flashing, manually restart services, modify pointers, or run recovery
   commands without separate owner approval. Slot B retains a valid RC7
   SquashFS and the RC7 release tree verifies, but any recovery action is
   outside this read-only audit.

## Evidence bundle

Sanitized evidence is under `revival/artifacts/phase3n-b/`:

- `post-flash-audit.json` — overall verdict and check table
- `slot-audit.json`, `runtime-activation-audit.json`,
  `overlay-audit.json`, `compatibility-audit.json`
- `health-audit.json`, `moonraker-history-audit.json`,
  `klipper-mcu-audit.json`, `ota-isolation-audit.json`,
  `original-ui-api-audit.json`
- `stability/stability-samples.jsonl`, `stability/stability-summary.json`
- `evidence-index.json` — file hashes

No credentials, serial numbers, MAC addresses, user G-code filenames or raw
device logs are included. No device write or state change was made.
