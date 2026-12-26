# Phase 3I — RC7 physical acceptance failure and authorized live recovery

**Date:** 2026-12-26 (Europe/Berlin)
**Device:** `spad-d399`, 192.168.178.70
**Original RC7 baseline:** commit `deda4ec06cd5f51b82fa40f3749d296088a5280a`
**Outcome:** original RC7 artifacts failed physical acceptance; after explicit
owner authorization, the live device was recovered to **RC7 active and healthy**
with **no MCU flashing, heating, motion, G-code, factory reset, partition write
or full firmware flash**. **No RC8 was built.**

## 1. Physical acceptance failure of the original RC7 build

Read-only audit of the freshly installed RC7 device found that the rootfs did
boot on **slot B** (`root=/dev/mmcblk0p8`) and the overlay migrator really ran,
but the runtime was unusable:

| Item | Observed after original RC7 install |
|---|---|
| Active runtime | `current -> releases/rc4`, not rc7; rc7 trial rolled back at `01:30:34Z`; `.phase3-activation-rejected` fallback rc4 |
| Overlay ledger | `applied`, all 18 managed hashes matched the original RC7 manifest, 10 files replaced/8 already-current, backup committed |
| Guarded init scripts | all 8 `klipper_service*`/`moonraker_service*` began with `# begin RC4 slot-A compatibility` **before** the shebang and failed with `OSError: [Errno 8] Exec format error`; the legacy exec target was also wrongly nested as `legacy-a-init/etc/init.d/<name>` |
| Routing proxy | no process/listener; procd crash loop, because the new RC7 init passed unconditional `--ota-isolation` while fallback `current` selected the rc4 routing_proxy module (0 OTA-isolation markers) |
| Services | Klipper and all four Moonraker instances were down; builder/routing-proxy could not sustain service; UI logged 184 settings-proxy CORS errors |
| Slot A | read-only SquashFS superblock matched audited RC6 exactly (`bytes_used` 490,386,940; `mkfs_time` 1,798,193,491); slot B matched audited RC7 |

Root cause was in the newly written phase 3I overlay payload generator:
`write_manifest()` prepended `guard_for(rel)` before the lower script and passed
the rootfs-relative path (including `etc/init.d/`) into the legacy exec target.
The offline RC7 audit only checked the wrong hash prefix and did not test an
executable payload or direct invocation, so the defect passed the offline gate.
Once the runtime rolled back to rc4, the already-migrated RC7 routing-proxy
init was incompatible with the rc4 module.

## 2. Authorized recovery sequence

### 2.1 Idle gate and verified backup

Before any write, the device reported `busy_slots=[]`, `unknown_slots=[]`,
`safe_to_restart=true`, no `klippy.py`/`moonraker.py` process, no active
updater (only the passive `swupdate-progress -w`), and no trial. A complete
pre-recovery backup was created under
`/mnt/UDISK/sonicpad/recovery-backups/pre-rc7-recovery-20261226T0240Z`:

- all overlay upper init scripts and `runtime_boot.sh`;
- `overlay-managed/current` manifest and all payloads;
- `overlay-migration.json`/log, `health.json`, `runtime_boot.log`,
  `service_control.log`, `runtime-ready`;
- `.phase3-activation-rejected`, `.phase3-restart-pending`, pointer targets,
  release-manifest hashes and the existing overlay-backups tree.

51 file records were captured; the 58,487-byte archive has SHA-256
`daab02400ca2731f409cb3a926c8c15950565668756a649ca8fefa8c32ec1fc3` and was
downloaded locally with matching hash before any modification.

### 2.2 Quiesce and repair

Health retry churn and the crash-looping routing proxy were stopped via their
native init scripts. The repair prepared corrected payloads and let the normal
transactional migrator apply them:

1. Rebuilt the eight guarded init files as `shebang + guard + lower body`:
   first line `#!/bin/sh /etc/rc.common`, then the existing RC4 slot-A guard
   with the legacy target corrected to
   `/usr/lib/sonicpad/legacy-a-init/<basename>`.
2. Changed `etc/init.d/sonicpad-routing-proxy` to probe the active runtime's
   `routing_proxy.py` for `--ota-isolation` and pass the flag only when the
   capability exists. An RC4 fallback gets the old command line without the
   flag; RC7 gets `--ota-isolation`.
3. Updated `overlay-managed/current` manifest and payloads:
   old manifest `482e5b78…523d` → repaired manifest
   `fd7c22d7dd74aaca2004e6fa8a31e616176005dc6ce70392aef355faeb15280a`.
   Historical bad/old hashes were added to `known_shadow_sha256`.
4. Ran the existing `phase3h_overlay_migration.py apply` transaction. It
   created a new committed backup
   `overlay-backups/1.0.6.54.27-rc7-20261226T030430Z-7819` containing the nine
   pre-repair files, replaced them atomically, verified all 18 managed paths,
   and wrote ledger `status=applied` with `verification.ok=true` at
   `2026-12-26T03:04:31Z`.

Corrected live hashes:

- routing-proxy init: 1,285 B `1383dc4ce6f6cfed2d21bb8856059d6c4517203812eddbd84ab3426f6586765c`
- klipper_service / .2 / .3 / .4: `8bdccab9…f38`, `6733cbbf…812`,
  `f7064620…7cf`, `da603d23…e83`
- moonraker_service / .2 / .3 / .4: `16d5be44…e91`, `6017e28d…ccc`,
  `1d43c4a3…a24`, `e954db61…569`

Direct native validation before activation: `/etc/init.d/<name> enabled`
returned rc=0 for all eight guarded scripts and the routing proxy; direct
`/etc/init.d/sonicpad-routing-proxy start` under the still-active rc4 runtime
started PID 7999 on 127.0.0.1:8005 with **no** `--ota-isolation` and
`/__sonicpad_health` returned 200. This proved both direct executable
invocation and RC4 fallback compatibility.

### 2.3 Transactional activation and trial commit

With no Klipper process present, stale volatile `/tmp/klippy_uds` from the
earlier failed rollback was removed after confirming no Klipper process, so
printer safety reported `unknown_slots=[]` again. `phase3_runtime_manager.py
activate --version rc7` then:

- checked printer safety (`busy_slots=[]`, `unknown_slots=[]`);
- activated rc7 in the existing anchored journal: `previous=rc4`,
  `current=rc7`, `.phase3-trial` anchored to rc7 manifest
  `f2ea28ab…5177`;
- restarted all services: all 14 stop/start actions returned rc=0; verification
  passed.

Health supervisor was started immediately (within the 60-second trial window).
It observed healthy samples, committed the trial at
`2026-12-26T05:23:33Z` (15 s after start), leaving no `.phase3-trial`,
`.phase3-activation-rejected` or `.phase3-restart-pending` marker and
`previous -> releases/rc4` intact. `runtime-ready` was atomically corrected
from the stale `releases/rc4` text to:

```text
release=releases/rc7
seed_version=rc7
time=2026-12-26T05:25:14Z
```

Two intermediate operational retries are recorded for transparency: an initial
trial activation rolled back because health was started after the 60 s trial
window; a following activation was refused because the failed rollback had
left a stale `/tmp/klippy_uds` and printer safety classified slot 1 unknown.
Clearing the stale socket after process confirmation and starting health in
the same script resolved both.

### 2.4 MCU endpoint

Klipper first entered `error` because `/dev/serial/by-id/usb_serial_2` was
absent; only the 4-port USB hub was enumerated. A read-only hub authorization
cycle did not find the printer; the owner then checked/reconnected the printer
MCU USB/power. `/dev/serial/by-id/usb_serial_2 -> ../../ttyUSB0` appeared and
Klipper loaded the preserved MCU without any flash:
`v0.14.0+c9559fa-20261224_215947-spad-d399` (155 commands).

## 3. Final recovered state and validation

**Runtime**

- `current -> releases/rc7`; `previous -> releases/rc4`; no trial, pending,
  rejected or restart-pending markers.
- `runtime-ready`: release `releases/rc7`, seed_version `rc7`.
- Overlay ledger `applied`, manifest `fd7c22d7…5280a`, all 18 paths verified,
  backup manifest committed (`fd7c22d7…5280a`).
- Klipper path `releases/rc7/klipper`, ready, `v0.14.0+c9559fa`; MCU version
  `v0.14.0+c9559fa-20261224_215947-spad-d399`; all four Moonraker instances
  `v0.11.0+985c1d0` on 7125–7128; builder on 8070; routing proxy PID 8111 on
  127.0.0.1:8005 with cmdline `... --dynamic-origin --ota-isolation`.
- Proxy health JSON: `status=ok`, `ota_isolation=true`, `bootguide_guard=true`.
- Read-only OTA GET `get_system_upgrade_info` returned HTTP 200 `code=0000`
  with `current_version=version=0` and empty download URLs. Blocked-method
  POST probes remain deferred.

**TLS**

- All four Moonraker processes have process-env
  `SSL_CERT_FILE=/mnt/UDISK/sonicpad/current/site/moonraker/certifi/cacert.pem`
  and `REQUESTS_CA_BUNDLE` to the same path; bundle is 223,646 B / 113 roots /
  SHA `bb92c6ac…be00d1`; verification is not disabled.
- The last certificate failures in all four logs remain from the prior boot
  (last `2026-12-26 02:27:xx`); no new `CERTIFICATE_VERIFY_FAILED` lines
  occurred after RC7 recovery. A device-side Python HTTPS GET to
  `https://api.github.com/` with `SSL_CERT_FILE` pointing at the pinned bundle
  returned HTTP 200 and default verify paths reported that file.

**Stability monitor**

23 samples every ~30 s from `05:45:22Z` to `05:57:14Z` (711.7 s uptime span,
>10 min) all showed:

- healthy true, current `rc7`, previous `rc4`, trial/committed,
  failure_streak 0, verify_ok true, all 7 freshness values 1;
- Klipper `ready`, MCU expected version, print state `standby`;
- four Moonraker instances, proxy health true, `ota_isolation=true`;
- PIDs unchanged for the entire monitor: Klipper 16991, Moonraker slots
  16970/8061/8077/8091, builder 8101, routing proxy 8111, health 8276;
- health sample_count 264→407, zero errors; no rollback and no crash loop.

A later post-source-fix check at `06:14:19Z` still reported healthy true,
current rc7, sample_count 612, Klipper ready, MCU expected and no rejection.

**Preserved data and resources**

- Printer configs unchanged: `printer.cfg` 6,995 B
  `4f658a58…ebd9`; slot-1 `moonraker.conf` 1,697 B `9b2be46a…381c`;
  all four `cx_printer.cfg` 56 B `ce8b1417…7e78`; Moonraker slot 2–4 config
  hashes unchanged; G-code files present with original sizes
  (`Clothespin_PLA_20m17s.gcode` 672,692 B and
  `phase3g_firstlayer_10c98222.gcode` 595 B). Overlay migration touches only
  firmware system paths; user data was never a migration target.
- Final at 05:59Z: uptime 13,310.61 s, load 0.66/1.12/0.91; MemTotal
  2,030,720 kB, MemAvailable 1,405,220 kB, MemFree 31,620 kB, swap 0; root
  overlay 32.1 MB/282.5 MB (12%), UDISK 937.3 MB/5.7 GB (16%), `/tmp` 10.1 MB
  (1%); thermal zones CPU 43.443 °C, GPU 43.376 °C, DDR 44.113 °C; extruder
  16.69 °C / bed 15.60 °C with targets 0.

## 4. Source-generator fixes after live recovery passed

The live recovery passed before source changes were made. The follow-up changes
then corrected the generators and regression suite:

1. `phase3h_overlay_migration.py`
   - `guarded_payload()` inserts the guard **after** the existing shebang,
     uses the legacy basename (never rootfs-relative path), and produces
     executable bytes matching the live repaired hashes above.
   - `validate_managed_payload()` enforces shebang at byte zero for every
     managed init and the correct non-nested legacy target for guarded scripts;
     `write_manifest()` and `verify()` call it.
   - `KNOWN_SHADOWS` now recognizes both old RC4 and broken/repair RC7 hashes.
2. `phase3_rootfs.py`
   - added idempotent `patch_routing_proxy_init_text()`/builder constants that
     generate the capability-conditional `OTA_FLAG` block; `enable_ota_isolation`
     uses it. The generated init is byte-identical to live repaired
     `1383dc4c…765c`.
3. `phase3h_rc7_boot.verify()` and `phase3i_rc7_audit.py`
   - verify shebang-first executable payloads, correct legacy basename targets,
     guard presence, and the conditional/fallback-compatible routing-proxy flag
     instead of accepting hash-only or unconditional inline flag matching.
4. Regression tests (`test_phase3i_rc7_architecture.py`, updated
   `test_phase3h_ota_isolation.py`)
   - direct kernel execution of all 8 generated guarded payloads with marker
     present (RC7 body) and marker absent (legacy payload exec by basename);
   - transactional migration/repair of the previous guard-first broken upper
     file and stale overlay routing-proxy, with verified backup/rollback;
   - actual shell execution harness proving `--ota-isolation` is selected for
     an RC7 module and omitted for an RC4 fallback module;
   - boot activation/commit/rejection/rollback tests retained.

Final offline runs: **153 tools tests OK** and **24 routing-proxy tests OK**.
The runtime routing-proxy module, Klipper/Moonraker versions, MCU, Qt bridge,
UI assets, printer configs and G-code were not changed by these fixes.

## 5. Status and limits

- **Physical recovery: PASS.** Live device is healthy on RC7 with committed
  trial, active guarded routing proxy, four Moonraker instances, Klipper +
  expected MCU, original UI, TLS bundle and preserved configs/G-code; stable
  over the >10-minute monitor.
- **Original RC7 images at `deda4ec` remain defective** (guard-before-shebang /
  nested legacy path / unconditional routing flag). The live device was
  repaired in place from verified backups; the original images were not
  rebuilt and are not suitable for reinstall. The source generator fix is in
  the follow-up commit; **no RC8 was built**.
- Active blocked-method OTA POST tests, UI Generate/Export, MCU flashing,
  heating/motion, factory reset and a full reboot rehearsal remain deferred
  and require separate approval.
