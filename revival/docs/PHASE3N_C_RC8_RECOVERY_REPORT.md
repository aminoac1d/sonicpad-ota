# Phase 3N-C — RC8 live recovery and durable overlay/restart correction

**Date:** 2026-12-31 UTC (live repair executed 04:55–05:04Z)

**Base commit:** `02d666e` (plan) on `phase2d/native-builder-corrections`

**Target:** SonicPad `spad-d399` (`192.168.178.70`)

> **Continuation (2026-12-31, later):** after the USB MCU cable was
> reconnected and the adapter re-enumerated, the audited RC8 activation was
> completed at `05:46Z` with the 180 s trial window, MCU and compatibility
> modules validated, and two 15-minute stability windows run. See
> [PHASE3N_C_RC8_ACTIVATION_AND_STABILITY_REPORT.md](PHASE3N_C_RC8_ACTIVATION_AND_STABILITY_REPORT.md).
> The status below is the historical first-stage recovery status.

## Status: **live repair complete on rc7; RC8 runtime activation blocked by physical USB MCU disconnect**

The overlay bootstrap/helper defects and the restart deadlock are fixed in
source and repaired transactionally on the device. Services are running again
on the verified current runtime `releases/rc7`, the stale `/tmp/klippy_uds2`
holdout was removed, and `restart_pending` was cleared honestly through the
fixed service controller. The RC8 rootfs remains active on slot A and its
managed overlay is now the trusted RC8 lower set.

**RC8 runtime activation was intentionally not attempted.** The kernel logged
the CH341 USB MCU adapter disconnecting at uptime 9577.8 s
(~2026-12-31T01:40:56Z, before this recovery), and it has not re-enumerated.
`/dev/serial/by-id/usb_serial_2` and `/dev/ttyUSB0` are absent; only the USB
hub remains. Klipper slot 2 reports
`mcu 'mcu': Unable to connect`. RC8's trial gate requires configured
Klipper/compatibility readiness, so forcing activation would fabricate
readiness or leave a stuck trial. The health supervisor correctly records
`healthy=false`, `expected_offline_slots=[2]`, `infrastructure_ok=true`,
`trial_result=null`, and does not restart/rollback without a trial.

No reflash, SWU install, FEL/PC operation, partition/block-device write, bootenv
change, MCU flash, factory reset, printing, movement, heating or user-data
removal occurred. Slot B and all user data are preserved.

## 1. Confirmed root causes

### 1.1 Overlay bootstrap shadowing (RC8 rootfs active, old RC7 upper wins)

The old upper overlay contained the RC7 bootstrap manifest **and its complete
18-file payload tree**:

* lower `/rom/usr/lib/sonicpad/overlay-managed/current/manifest.json`
  `866b3c71292d28c64185cbc5a3cade33c5c9d04ab5ae771fe3fb7899324a2d68`
* old upper/merged manifest
  `9d16545745cb818d7bb41ec0a4fe83224a7ccc51f27a4b395ff153c346f40798`
* ledger still RC7 `status=applied`, `changed=0`.

The previous migrator read the merged manifest, treated the stale ledger as
already applied, and never adopted the lower manifest/payload. The old upper
also shadowed 7 managed paths (`klipper_service` ×4, `health_supervisor.py`,
`phase3f_qt_bridge_compat.py`, `runtime_boot.sh`) and two firmware-owned
helpers outside the 18-file set (`phase3k_multiprinter.py`,
`moonraker_compat/sitecustomize.py`). The effective Klipper init scripts
omitted `/usr/lib/sonicpad/klipper_compat`.

### 1.2 Restart deadlock after failed trial rollback

`service_control.restart()` issued all stop calls successfully, then its
`stopped()` watchdog treated a leftover `/tmp/klippy_uds2` socket (no Klipper
process, no listener) as a running Klipper instance. It timed out with
`services did not stop within 20s`, returned before starting anything, and
left `.phase3-restart-pending` (`restart_failed:1`). Health then saw slot 2 as
`unknown` because `printer_state` used `os.path.exists(uds)`, and deferred
retry forever. The old live health supervisor was the stale RC7/Phase3J copy.

### 1.3 Trial window

The packaged health default of 60 s from activation is too short for a cold
4-Moonraker + Klipper + compat startup when a trial rollback is racing it. The
corrected source default is 180 s; this is bounded and still rolls back a
genuinely unhealthy release. The in-rootfs historical RC8 asset still has the
60 s default; the live activation step below explicitly starts the supervisor
with `--trial-timeout 180`.

## 2. Permanent source fixes

* `revival/tools/phase3h_overlay_migration.py`
  * reads/validates manifest, payload, canonical files and helpers from the
    trusted immutable lower rootfs (`--lower /rom`; live root auto-detects
    `/rom`), verifies read-only mount, release marker, manifest hash, payload
    hashes and guarded payload structure without importing build-only helpers;
  * validates the old bootstrap manifest/payload closure against known hashes
    and coherent prior manifest, then atomically replaces bootstrap manifest,
    payload, managed files and firmware-owned helpers with backup/rollback;
  * fails closed on unknown upper hashes, unrecognised payload files and
    tampered lower payloads; stale ledger no longer causes false success;
  * writes a lower-sourced ledger, verifies the effective merged/upper result,
    and is idempotent (`already-applied`).
* `revival/tools/phase3h_rc7_boot.py` — boot init template passes `--lower /rom`.
* `revival/tools/printer_state.py` — distinguishes a proven-stale Klipper UDS
  (no process, socket, connection refused) from a live/unknown instance;
  reports `stale_uds` / `stale_uds_slots`; genuine busy/unknown/active process
  cases remain gated.
* `revival/tools/service_control.py`
  * stop watchdog checks owned process identities, ports and live UDS
    listeners, not mere socket paths;
  * verifies a quiescent stack before starting, cleans only proven-stale
    root-owned `klippy_uds*` sockets, never starts from an active/unknown stack;
  * adds explicit `restart --recover-stopped` bounded recovery, removes stale
    pending only on success, and writes a visible pending marker on stop/start
    failure;
  * `--force` no longer turns its override notice into an unconditional failure.
* `revival/tools/phase3_assets/usr/lib/sonicpad/health_supervisor.py`
  * uses bounded proven-stopped recovery for pending retry/rollback restart;
  * default trial timeout is 180 s.

## 3. Reproductions and tests

New `revival/tools/test_phase3n_c_recovery.py` (11 tests) covers the real old
bootstrap manifest/payload + helpers + stale ledger vs. trusted lower,
idempotence/rollback, unknown helper/payload/tampered-lower fail-closed, stale
socket vs. live/regular-file UDS, bounded recovery, stop timeout, partial
start and pending retry.

`revival/tools/phase3n_c_recovery_rehearsal.py` mounts the actual RC8 extracted
rootfs as a read-only `/rom`, the actual live upper snapshot as the overlay
upper layer, and runs the fixed migrator under the rootfs Python 3.7:
**15/15 checks passed**, including 17 changed items, lower-sourced ledger,
rollback restoration, idempotence and symptom preservation. The complete
`phase3n_c_live_repair.py` flow was also rehearsed in the same layered chroot
and returned `ok=true`, `changed=17`.

| Check | Result |
|---|---|
| Tools suite | **258 tests OK, skipped=1** (53 s) |
| Routing-proxy | **24 OK** |
| Real pinned Klipper catalog | **49/49 OK** (`SONICPAD_KLIPPER_DIR=/root/rc7-audit-klipper/klippy`, pinned deps) |
| New Phase 3N-C tests | **11 OK** |
| Layered chroot overlay rehearsal | **15/15 checks OK** |
| Live repair script rehearsal | **ok, changed=17** |

Evidence: [full suite](../artifacts/phase3n-c/full-suite-tools.log),
[routing proxy](../artifacts/phase3n-c/routing-proxy.log),
[real catalog](../artifacts/phase3n-c/real-klipper-catalog.log),
[overlay rehearsal](../artifacts/phase3n-c/overlay-rehearsal.json),
[live repair rehearsal log](../artifacts/phase3n-c/live-repair-rehearsal.log).

## 4. Live repair result

Backups were captured before writes:

* off-device: `/overlay/upper` snapshot, state/markers/pointers snapshot, user
  config/history archive, slot B SHA-256 and preflight hashes (private
  artifacts, not published);
* on-device under `/mnt/UDISK/sonicpad/overlay-backups/`:
  `phase3n-c-backup-20261231T045539Z-19611` (upper/state tar, affected files,
  prewrite hashes, user checksums, lower source copies) and
  `phase3n-c-overlay-apply-20261231T045550Z` (migrator transaction backup).

Health was stopped first and no health process remained during writes. The
repair verified no busy/unknown printer and a proven-stopped stack, installed
the three fixed runtime helpers via atomic merged-path writes, then ran the
fixed migrator against `/rom` with manifest pin `866b3c71…`:

* **changed = 17**: 7 managed replacements, 7 bootstrap payload replacements,
  1 bootstrap manifest replacement, 2 helper replacements;
* merged and upper manifest = `866b3c71…`; ledger `applied`, source
  `trusted_lower=true`, lower `/rom`, `rootfs_version=1.0.6.54.28-rc8`;
* second apply returned `already-applied`; independent verify returned
  `ok=true`; prewrite/result hashes are recorded in the repair result;
* fixed helpers installed: `phase3h_overlay_migration.py`
  `07f70c50…`, `service_control.py` `85831d0d…`, `printer_state.py`
  `d2659b5b…`; helpers now match lower:
  `phase3k_multiprinter.py` `1ecb4424…`,
  `sitecustomize.py` `0ee6a320…`;
* user-data checksum manifest (281 files) identical before/after:
  `c954806f52c7b56465968158a08fcca08f6af63b32535aa5a8e5e5ef7cb23799`.

Evidence: [repair result](../artifacts/phase3n-c/live-repair-result.json),
[prewrite](../artifacts/phase3n-c/live-prewrite.json),
[service recovery](../artifacts/phase3n-c/live-rc7-service-recovery.json),
[post-recovery audit](../artifacts/phase3n-c/post-recovery-audit.json),
[slot B hashes](../artifacts/phase3n-c/slot-b-sha256.txt).

### Restored service stack (current runtime rc7)

`service_control.py restart --recover-stopped` ran at 04:58:25Z, removed the
stale `/tmp/klippy_uds2`, started Klipper slot 2, all four Moonraker instances,
builder and routing proxy, cleared `restart_pending`, and verified all
services. It did **not** stop active services or use unknown bypass.

* Moonraker HTTP 200 on 7125/7126/7127/7128; history API slot 1 returns
  5 jobs; DB row counts remain **5/5/0/0**; UI multi-machine API returns 200;
* builder local `/health` and routing-proxy local `/__sonicpad_health` return
  `status=ok`, `ota_isolation=true`, `bootguide_guard=true`;
* nginx static root and `/machine/multi_machine` return 200; backend `:8004`
  returns 200;
* Klipper slot 2 is connected to Moonraker but reports the physical MCU error;
  health reports `healthy=false`, `expected_offline_slots=[2]`,
  `infrastructure_ok=true`, `trial=null`, `restart_pending=false`, no
  `trial_result`, `failure_streak` increasing only because the printer is
  offline (not infrastructure failure);
* `.phase3-activation-rejected` remains present with the original RC8 failure
  manifest hash; no `.phase3-trial`, `.phase3-pending` or
  `.phase3-restart-pending` exists;
* slot B SHA-256 identical before/after
  `8f39f97d4249b791a74edade992c5ce7aeda3ea9c2ea6f7f5d1d50372a3e47b2`;
  `fw_printenv` unchanged (`bootA`/`rootfsA`/`A`/`1.0.6.54.28`); no reflash,
  no bootenv or partition change.

## 5. Remaining blocker and next step

**Owner action required:** reconnect/reseat the Ender-3 S1 Plus USB serial
adapter (`ch341`, previously `/dev/serial/by-id/usb_serial_2 -> ttyUSB0`).
The kernel logged USB disconnect at uptime 9577.8 s and no serial device is
currently enumerated. No motion, heating, print or MCU flash was attempted.

After the adapter re-enumerates:

1. Verify `/dev/serial/by-id/usb_serial_2` exists and Klipper slot 2 reaches
   ready/idle (health `unexpected_klipper_errors=[]`, infrastructure healthy).
2. Stop the managed health process and start the supervisor with
   `--trial-timeout 180`; the packaged RC8 in-rootfs health asset still has
   the historical 60 s default, while the corrected source default is 180 s.
3. Run the audited release-manager transaction:
   `/usr/bin/python3.7 -B /usr/lib/sonicpad/phase3_runtime_manager.py activate --root /mnt/UDISK/sonicpad --version rc8`.
4. Require trial commit: `current=releases/rc8`, no `.phase3-trial`, no
   rejection marker, healthy with Klipper/compat status present, all four
   Moonraker ports, UI/OTA/builder/history checks; then restart health via
   native init and monitor. If it fails, let the fixed service controller
   restore rc7 and report honestly.

Do not reflash, write partitions/bootenv, reinstall the defective historical
RC8 package, or erase rejection markers manually. The source fixes are ready
for a fresh version after owner review; no package was built or published in
Phase 3N-C. Final physical acceptance is **not** claimed.
