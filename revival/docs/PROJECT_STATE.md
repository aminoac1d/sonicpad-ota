# SonicPad Revival — Project State (Phase 3Q — RC10 private corrective candidate; offline GO only)

**Current status date:** 2027-01-01 UTC (RC10 built/audited/rehearsed offline; **no RC10 live device contact, install, flash, reboot or release**)
**Phase 3Q result:** **Private RC10 `1.0.6.54.30-rc10` corrective candidate built, audited and rehearsed offline; NOT installed/flashed, NOT approved for physical use.** Baseline `ce7e359b…` on `phase2d/native-builder-corrections`; remediation commits `7cf6265c…` and `5100d2c2…`, followed by this documentation/evidence commit. RC10 adds generation-aware `runtime-ready`/`boot_id` gating, early marker invalidation, activation after extraction/migrations and truthful installed-vs-effective identity (`runtime-identity.json`, health fields, read-only nginx `/sonicpad/runtime-status`); explicit Moonraker upload+print 409 with slot/port attribution and no cross-slot redirect; restored stock four-route Moonraker/Klipper extruder contracts, Sprite UI rotation-distance fix, validation/idle guard and SAVE_CONFIG persistence; M25 routed through real PauseResume with visible invalid-resume error and local events; RC9 overlay shadow compatibility; multiprinter daemon generation guard. Private bundle at `H:\Ai projects\SonicPad\artifacts\phase3c\private\rc10` (outside Git; verified `SHA256SUMS`): rootfs `32d517f1…` 490,536,960 B; release `4657003d…` 103,286,831 B; full SWU `371df3f7…` 502,526,464 B; minimal SWU `396693b7…` 501,510,144 B; PhoenixSuit IMG `26ea7014…` 1,010,483,200 B; schemas `sonicpad-phase3q-rc10-rootfs/1`, `sonicpad-phase3q-swu/1`, `…-swu-minimal/1`, `…-phoenix-img/1`. Offline validation: **273 tools tests OK (skipped=1), 24 proxy OK, 49/49 real pinned Klipper catalog OK, 9 new RC10 tests; final audit AUDIT_RC=0; release scan 21,720/21,765 files, 0 unresolved; final-rootfs overlay rehearsals 7/7; final-rootfs runtime rehearsals 3/3; real Klipper/Moonraker M25, extruder, two-slot upload and packaged ARM64 nginx labs PASS**. All 120 matrix rows reviewed and retained: **9 PASS (offline), 92 PARTIAL, 12 UNTESTED, 3 FAIL, 1 UNSUPPORTED, 1 INTENTIONALLY_DISABLED, 2 N/A**; dispositions 13 fixed_offline, 44 retested_offline, 25 unchanged_static, 25 hardware_gate, 6 vendor_blocker, 2 safety_deferred, 2 unchanged_offline, 1 policy_disabled, 2 N/A. Remaining FAIL: CAM-006/007/008; UNSUPPORTED CAL-009; SAFETY-005 disabled. **No RC10 physical acceptance is claimed; RC9 live remains NO-GO (last Phase 3P snapshot: RC9 rootfs on slot B, RC8 fallback runtime, job 000009 paused with CH341 MCU absent).** Owner must separately handle hardware/job disposition and approve any install/flash; factory reset/FEL remain separate destructive gates. Evidence: [PHASE3Q_RC10_CONSOLIDATION_REPORT.md](PHASE3Q_RC10_CONSOLIDATION_REPORT.md), [RC10_ACCEPTANCE_AND_RECOVERY_GUIDE.md](RC10_ACCEPTANCE_AND_RECOVERY_GUIDE.md), `artifacts/phase3q/` (120-row matrix, ledger, sanitized build/audit/scan/rehearsal/lab logs). **STOP before physical installation/recovery; no live contact in this milestone.**

**Historical Phase 3P header (retained for history):**

**Current status date:** 2027-01-01 UTC (read-only live audit + isolated labs; no fixes, build, flash, restart or POST)
**Phase 3P result:** **NO-GO for RC9 stable release.** The owner-installed RC9 `1.0.6.54.29-rc9` rootfs is on active slot B (`root=/dev/mmcblk0p8`, `bootB/rootfsB`, `swu_version=1.0.6.54.29`) and the shared overlay/helpers verify as RC9 (`f70109ed…`, 18/18 managed files, trusted lower), but the effective runtime is **RC8 fallback**: `current=releases/rc8`, `previous=releases/rc7`, RC9 trial `rolled_back` at `2026-12-31T12:18:30Z` with `trial_healthy_samples=0`, rejection marker fallback `rc8`, and all runtime processes resolve `releases/rc8`. Boot-relative process starts (nginx/Qt/MCU/health/vendor at 6-13 s) predate `runtime-ready` (~192 s) and trial activation (~72 s); health freshness requires processes started at/after trial activation, so the trial never became eligible. The rejection marker prevents automatic retry; the backend reports `V1.0.6.54.29` while the effective runtime is rc8.

Owner-reported real print (history job 000008, `2026-12-31T15:28:47Z`–`17:37:28Z`, completed) and the later OrcaSlicer job 000009 both ran on the **RC8 fallback runtime**; this is not RC9 runtime acceptance. Job 000009 paused at offset 444804 on G-code `M25` (after `;PAUSE_PRINT`), then the CH341 USB MCU disconnected at uptime 24003.2 s (~`18:54:03Z`); Klipper shut down, heaters target 0, and the job has remained `paused`/`klippy_shutdown` at 37.83% with MCU absent. A 15-minute read-only window (31 samples) showed no new restart/communication event but health false and job paused. The earlier RC8 slot-2 restart transient did not recur; its cause remains unresolved.

Three regressions were investigated: (1) OrcaSlicer Wi-Fi upload auto-start: port-80 `/api|/server` routes to slot 1 (7125, unconfigured) while configured printer is slot 2 (7126); shared upload root makes files visible and start failure on slot 1 is swallowed into a 201 upload response; stock nginx has the same mapping, so exact client host/port/action needs owner confirmation; (2) Sprite Extruder selection: original UI sends stale `rotationDistanceValue` in `set_press_advance` and calls stock Klipper `set_extruder_rotation_distance`/`set_extruder_gear_ratio` webhooks that are absent from RC9 Klipper; no compatibility shim found (static); (3) inserted M25 pause: `M25` stops `virtual_sdcard` without setting `pause_resume.is_paused`, so touchscreen/Moonraker Resume returns HTTP 200 while Klipper aborts **“Print is not paused, resume aborted”**; isolated real-module lab confirms and shows M24 resumes.

Parity matrix (120 rows; all 113 historical IDs preserved + 7 new granular rows): RC9 status 8 PASS, 85 PARTIAL, 11 FAIL, 12 UNTESTED, 2 N/A, 1 UNSUPPORTED, 1 INTENTIONALLY_DISABLED; evidence types 28 live_read_only / 37 offline / 36 static / 19 untested. Wiring graph: 722 nodes, 2,367 edges (2,333 static inventory mappings, 34 explicit findings: 14 verified live, 2 verified offline, 11 broken confirmed, 3 unresolved, 4 gated/known boundary). These are not exhaustive behavioral coverage; 123 Cython modules remain opaque.

Evidence: [PHASE3P_RC9_FINAL_FEATURE_AUDIT_REPORT.md](PHASE3P_RC9_FINAL_FEATURE_AUDIT_REPORT.md), [RC9_ACCEPTANCE_CHECKLIST.md](RC9_ACCEPTANCE_CHECKLIST.md), [PHASE3P_RC9_REMEDIATION_ROADMAP.md](PHASE3P_RC9_REMEDIATION_ROADMAP.md), `artifacts/phase3p/` (sanitized live audit/stability, three regression folders, 120-row matrix, wiring graph/coverage ledger, prioritized gaps, evidence index). No firmware was built/flashed, no live service/restart/POST/G-code/print/cloud action or user-data modification was performed. **Next:** owner decision on MCU/USB inspection and disposition of the paused job; separately approved corrective candidate addressing SYSTEM-021/022 and the three regressions; then cold-boot and supervised acceptance per RC9 checklist. Destructive factory reset/PhoenixSuit/FEL remain separate gates.

**Historical Phase 3O header (retained for history):**

**Current status date:** 2026-12-31 UTC (RC9 built/audited offline; no live device contact, flash or installation)
**Phase 3O result:** **Private RC9 `1.0.6.54.29-rc9` candidate built, audited, rehearsed and ready for owner review/approved installation.** Baseline `26d4e34`. RC9 folds the proven Phase 3I/J/K/M/M.1/M.2 and Phase 3N-C corrections into the read-only rootfs/release seed: trusted-lower `/rom` bootstrap and helper closure, stale-UDS-safe service control and bounded recovery, 180 s trial/health lifecycle, atomic commit/rollback `runtime-ready`, OTA isolation, TLS, BootGuide, multi-printer/status/discovery, Phase 3M.2 local bridge, Qt adapter and preserved vendor functionality. The captured repaired-RC8 upgrade rehearsal caught and fixed missing RC8 generated shadow hashes for health/runtime_boot; RC9 now upgrades repaired RC8 (5 changes) and all overlay/runtime fallback cases pass. Owner reports successful real printing and successful reboot on repaired RC8 (recorded as owner confirmation, not instrumented acceptance); original RC8 remains a defective historical artifact and is not reinstalled. Private bundle: `H:\Ai projects\SonicPad\artifacts\phase3c\private\rc9` (outside Git; verified `SHA256SUMS`): rootfs `b4af7691…` 490,528,768 B; release `efd24f81…`; full SWU `1d14e831…` 502,518,272 B; minimal SWU `4b7790f6…` 501,501,952 B; PhoenixSuit IMG `91f03630…` 1,010,466,816 B. Offline verification: **263 tools tests OK (skipped=1), 24 proxy OK, 49/49 catalog OK, 4 new RC9 tests**; final audit **ok: true**; release scan **21,764 files, 0 unresolved** (45 large skipped); stock `swupdate --check` passed both SWUs; IMG 41 entries, 8 V-checksums, 2 env CRCs, 26 immutable segments; **6/6 overlay cases, 15/15 trusted-lower checks, repaired-RC8→RC9 OK, 4/4 runtime boot/rollback/reboot cases OK, isolated loopback ARM64 lab with four Moonraker instances + Klipper print pause/resume/cancel OK**. Evidence: [PHASE3O_RC9_CONSOLIDATION_REPORT.md](PHASE3O_RC9_CONSOLIDATION_REPORT.md), [PHASE3O_RC9_ACCEPTANCE_AND_RECOVERY_GUIDE.md](PHASE3O_RC9_ACCEPTANCE_AND_RECOVERY_GUIDE.md) and `artifacts/phase3o/`. **No physical RC9 install, boot, flash or public release was performed; install only after owner review/approval and preflight/backup.** The unexplained single RC8 slot-2 restart remains unresolved; RC9 has no physical stability claim.

---

**Historical Phase 3N-C continuation header (retained for history):**

**Historical status date:** 2026-12-31 UTC (continuation: activation 05:46Z; final validation 06:46Z; monitoring 05:57–06:44Z)
**Phase 3N-C continuation result:** **RC8 runtime activated and committed; MCU connected; native health healthy; one clean 15-minute stability window after a brief slot-2 restart transient in the first window.** After owner reconnection, `/dev/serial/by-id/usb_serial_2 -> ttyUSB1` appeared and Klipper reconnected (`ready`, slot 2 `standby`, heaters target 0). Native health was switched to a detached supervisor with **`--trial-timeout 180`**; `phase3_runtime_manager.py activate --version rc8` completed (`rc=0`, stop/start actions all `rc=0`, `previous=releases/rc7`) and the trial committed at `05:46:52Z` (`current=releases/rc8`, health true, failure_streak 0, trial_result committed, compat expected/ok true, all trial/rejection/pending markers absent). Native `/etc/init.d/sonicpad-health` was restored at 05:47Z; diagnostic `runtime-ready` was refreshed atomically to `release=releases/rc8`. Final validation: active slot A rc8 rootfs; all 4 Moonraker ports HTTP 200; Klipper `ready` with MCU `Loaded 155 commands`/`Configured 1024 moves`; Klipper compat status `ok=true` (patches gcode_move/pause_resume/virtual_sdcard; commands M600/SWAP_RESUME; pid 22768; serial link usb_serial_2); Phase 3M.2 event bridge and Moonraker phase3m2/machine compat loaded for all four instances; UI/nginx/backend 200; OTA isolation and builder health OK; history DB rows 5/5/0/0; overlay manifest `866b3c71…`, ledger `applied`; slot B SHA-256 unchanged `8f39f97d…`; printer configs/G-code unchanged. Stability: window1 31 samples (05:57–06:12Z) had one transient slot-2 Klipper/Moonraker restart at `06:11:40Z` (~12 s, self-recovered, cause not identified in firmware logs, no USB/service_control/marker event), so strict window1=false; window2 31 samples (06:29–06:44Z) passed **all 18 strict checks** with no recurrence. Tests: **259 tools OK (skipped=1), 24 proxy OK, 49/49 catalog OK, 11 new Phase 3N-C tests**. Source adds atomic `runtime-ready` refresh on trial commit. No reflash/SWU/bootenv/partition/MCU flash/heating/movement; final physical printing acceptance remains owner-gated. Evidence: [PHASE3N_C_RC8_ACTIVATION_AND_STABILITY_REPORT.md](PHASE3N_C_RC8_ACTIVATION_AND_STABILITY_REPORT.md) and `artifacts/phase3n-c/`. **Next:** review the corrected recovery, watch for recurrence of the one unexplained slot-2 restart, and separately approve a fresh candidate containing the Phase 3N-C source fixes; no new package built.

---

**Historical Phase 3N-C first-stage header (retained for history):**

**Historical status date:** 2026-12-31 UTC (live repair executed 04:55–05:04Z; read-only post-recovery audit 05:04Z)
**Phase 3N-C result:** **live overlay/restart repair complete; RC8 runtime NOT activated; final physical acceptance not claimed.** On active slot A (rootfs `1.0.6.54.28-rc8`), the fixed migrator reconciled **17** stale bootstrap items from immutable `/rom` (7 managed files, 7 bootstrap payload files, manifest, 2 firmware helpers) with backup/rollback and idempotent verification; upper/merged manifest is now `866b3c71…`, ledger `applied` from trusted lower, and the fixed migrator/service_control/printer_state helpers are installed. The stale `/tmp/klippy_uds2` was removed and `restart_pending` cleared via **bounded proven-stopped recovery**; Klipper slot 2, four Moonraker instances, builder and routing-proxy are running on **rc7** (`current=releases/rc7`, `previous=releases/rc4`). UI/nginx (200), original multi-machine API (200), history API/DBs (5/5/0/0), OTA isolation local health (`ota_isolation=true`) and builder local health are verified. **RC8 trial was not forced** because the physical CH341 USB MCU adapter disconnected at kernel uptime 9577.8 s; `/dev/serial/by-id/usb_serial_2` and `/dev/ttyUSB0` are absent and Klipper reports `mcu 'mcu': Unable to connect`, so health honestly reports `healthy=false`, `expected_offline_slots=[2]`, `infrastructure_ok=true`, `trial_result=null`, no pending/trial. Slot B SHA-256 (`8f39f97d…`) and user-data checksums (281 files) are unchanged; no reflash/SWU/bootenv/partition/MCU flash occurred. Offline: **258 tools tests OK (skipped=1), 24 proxy OK, 49/49 catalog OK, 11 new Phase 3N-C tests, 15/15 layered overlay rehearsal checks, live-repair chroot rehearsal ok**. Evidence: [PHASE3N_C_RC8_RECOVERY_REPORT.md](PHASE3N_C_RC8_RECOVERY_REPORT.md) and `artifacts/phase3n-c/`. **Next: owner reconnects the USB MCU adapter; then run the audited rc8 activation with a 180 s health trial window; do not reflash or reinstall the defective RC8 package.** Source fixes are ready for a fresh version after owner review; no package was built in Phase 3N-C.

---

**Historical Phase 3N-B header (retained for history):**

**Historical status date:** 2026-12-30/2026-12-31 UTC (read-only post-flash audit; no writes or recovery actions)
**Phase 3N-B verdict:** **NO-GO — RC8 post-flash acceptance failed.** Physical install is active on **slot A** (`root=/dev/mmcblk0p7`, `bootA`/`rootfsA`, `swu_version=1.0.6.54.28`; `/etc/sonicpad-release` = `1.0.6.54.28-rc8`), but the RC8 runtime trial was rejected and rolled back to `releases/rc7`; the RC8 overlay manifest/payload was never migrated (upper RC7 manifest `9d165457…` shadows lower RC8 manifest `866b3c71…`; ledger still RC7 `applied`, `changed=0`); effective health/Qt/runtime_boot/Phase3K/Phase3M compatibility files are stale old-upper copies; all four Moonraker ports (7125–7128) are down; Klipper/builder/routing-proxy are down (USB MCU link `usb_serial_2 -> ttyUSB0` and `klipper_mcu` exist, but no `klippy.py`/UDS or Moonraker); health is `healthy=false`, `unknown_slots=[2]`, `failure_streak` 107→437, `trial_result=restart_pending`, `restart_retry_result=deferred`; history APIs are unreachable (DBs retained, 5/5/0/0 rows); nginx static root is HTTP 200 but original UI APIs return HTTP 502; static OTA policy hashes match RC8 but routing-proxy is not enforcing. **15-minute stability monitor:** 31 samples, `23:14:01Z–23:29:01Z`; 0/31 rc8 active, 0/31 healthy, 0/31 Moonraker ports up, 31/31 `restart_pending`; state never recovered. Root-cause blockers: overlay-manifest shadowing/bootstrap, stale effective compatibility/init paths, and failed rollback service restart (`services did not stop within 20s`; restart pending). **Do not repeat flashing/restart services without owner approval.** Evidence: [PHASE3N_B_RC8_POST_FLASH_ACCEPTANCE.md](PHASE3N_B_RC8_POST_FLASH_ACCEPTANCE.md) and `artifacts/phase3n-b/`. **STOP: owner-authorized recovery/corrective phase required.**

---

**Historical Phase 3N-A offline candidate header (retained for history):**

**Date:** 2026-12-30 (offline only; no live device, camera, AI, cloud, USB, flash or reboot in Phase 3N-A)
**Phase 3N verdict:** **Private RC8 acceptance candidate `1.0.6.54.28-rc8` built, audited and rehearsed offline; NOT released, NOT installed/flashed and NOT approved for physical use.** Baseline `b0eae4a` plus Phase 3N tooling/evidence changes on `phase2d/native-builder-corrections`. Candidate: rootfs `091e492950fd…`, release `e1faec8c…`, full SWU `f9b152245698…`, minimal SWU `16c420fb…`, IMG `21d952bca18c…`; private bundle at `H:\Ai projects\SonicPad\artifacts\phase3c\private\rc8` with verified 17-entry `SHA256SUMS`. Offline validation: **247 tools tests OK (skipped=1)**, **24 routing-proxy tests OK**, **49/49 real pinned Klipper catalog OK**, **7 new Phase 3N tests**; final audit **ok**, release scan **0 unresolved**; **6/6 overlay** and **3/3 runtime** chroot rehearsals OK; loopback-only ARM64 Klipper/Moonraker service lab reached ready and exercised simulated print **printing→paused→printing→cancelled**. Two packaging defects were found and repaired before finalizing: missing RC7/Phase3J live overlay known-shadow hashes (would fail real RC7 upgrade) and stale `runtime-ready` content after rollback. **No physical install, cold boot, procd/PID1, GPIO/MCU, heating/motion/calibration/print, camera/SLR/LIDA/AI, multi-MCU, cloud/OTA, factory reset, PC/FEL or release operation occurred.** Matrix: 113 rows reconciled; **11 PASS, 82 PARTIAL, 3 FAIL, 14 UNTESTED, 1 UNSUPPORTED, 1 INTENTIONALLY_DISABLED, 1 N/A**; only SYSTEM-008 (UNTESTED→PARTIAL, offline empty-UDISK seed rehearsal) and SYSTEM-020 (FAIL→PARTIAL, offline candidate built) changed; CAM-006/007/008 remain FAIL. **Phase 3N report:** [PHASE3N_RC8_CANDIDATE_REPORT.md](PHASE3N_RC8_CANDIDATE_REPORT.md); evidence: `artifacts/phase3n/`; matrix: `artifacts/phase3l/feature-parity-matrix.csv`; reconciliation: `artifacts/phase3n/matrix-reconciliation.json`. **STOP before physical flashing/device contact; owner must review the exact candidate and separately approve Phase 3N-B.**

---

**Historical Phase 3M.2 header (retained for history):**

**Date:** 2026-12-29 (offline only; no live/device/camera/AI/cloud access in Phase 3M.2)
**Phase 3M.2 verdict:** **Offline local feature-parity implementation, fixtures and regression complete; live deployment, physical tests and RC8 packaging NOT performed.** Baseline `b03e9af…` (plan commit; descendant of `a8e67bf`). Added `phase3m2_klipper_compat.py`/`phase3m2_tool.py` and `phase3m2_moonraker_compat.py`: stock lifecycle/diagnostic events 601/602/603/605/606/607/701 and local-log events go to a bounded per-slot local JSONL spool with mock-only transport; stock `extras.tool` compatibility API and `compress_key701` restored locally; no cloud ping, `/mnt/UDISK/pipe` or vendor HTTP. Moonraker SQL history remains the sole history store; restored stock `/server/history/list_objs` alias and full-window `count` (verified against a SQLite schema fixture), and added a derived per-slot `printerN_totaltime` mirror from authoritative totals. Fixed the stock-identical Moonraker `saveFramesZip` `NameError` via a minimal loader patch. Phase 3M.1 recovery remains default-disabled; checkpoint identity now includes the recursive configuration include closure (macros/homing/mesh), with tests rejecting changed/missing/recursive/conflicting configs. Camera/SLR/LIDA/cloud capabilities are explicitly unavailable or blocked: stock SLR/LIDA motion/AI hooks are not enabled, and missing vendor plugins/hardware are recorded. Offline validation: **240 tools tests OK (skipped=1)**, **24 routing-proxy tests OK**, real pinned Klipper catalog **49/49 OK**, **19 new Phase 3M.2 tests**. **No live device contact, deployment, camera/AI/cloud access, physical operation, MCU/hardware action or RC8/SWU/IMG packaging.** **Phase 3M.2 report:** [PHASE3M2_LOCAL_FEATURE_PARITY_REPORT.md](PHASE3M2_LOCAL_FEATURE_PARITY_REPORT.md); evidence: `artifacts/phase3m2/`; updated matrix: `artifacts/phase3l/feature-parity-matrix.csv`. **STOP before Phase 3N physical testing or RC8 packaging.**

---

**Historical Phase 3M.1 safety/integration review (superseded by Phase 3M.2):**

**Date:** 2026-12-29 (offline only; no live access in Phase 3M.1)
**Phase 3M.1 verdict:** **Safety/integration review complete offline; Phase 3M power-loss implementation was unsafe and has been replaced by a policy-gated transactional design; live deployment, physical tests and RC8 packaging NOT performed.** Baseline `279bf51…` (Phase 3L audit + Phase 3M.1 plan). `phase3m_klipper_compat.py` was rewritten: failed recovery now aborts without any file G-code, turns heaters off, reports `print_stats` error, preserves bounded evidence and requires explicit new start; checkpoints use a stock pair + integrity manifest with full file/config/generation identity, reactor-thread complete-command boundaries and executed-queue proof; recovery uses real G28 homing and a model-specific owner policy (safe_z/clearance) and is **disabled by default**; delta/active mesh/multi-tool/unknown heaters/limits/laser rejected. Optional M600/SWAP_RESUME are conditional at `klippy:connect` (original UI material-break dialog traced to PAUSE/RESUME macros; its M600/SWAP_RESUME console strings are display-only); user macros are preserved, and SWAP_RESUME is exactly-once. Klipper compat status is written per slot and required by health/trial only for the active rootfs runtime (old fallback exempt); expected-offline/real-error/service-missing/busy/unknown semantics retested. Small-flash reconciliation: current 39 profiles = Phase2C 38 + HC32F460; canonical ARM64 build 36/38 with only STM32F042/SAMD21E15 capacity failures; four small AVR profiles build under canonical ARM64 (not x86) but lack verified board profiles; limited candidates stay disabled. Offline validation: **221 tools tests OK (skipped=1)**, **24 routing-proxy tests OK**, real pinned Klipper catalog **49/49 OK**, 28 new Phase 3M.1 tests using real pinned Klipper classes + controlled mocks. **No live device contact, deployment, physical operation, MCU/hardware action or RC8/SWU/IMG packaging.** **Phase 3M.1 report:** [PHASE3M1_SAFETY_INTEGRATION_REVIEW.md](PHASE3M1_SAFETY_INTEGRATION_REVIEW.md); evidence: `artifacts/phase3m1/`; updated matrix: `artifacts/phase3l/feature-parity-matrix.csv`. **STOP before Phase 3N/physical testing or RC8 packaging.**

---

**Historical Phase 3M offline implementation header (superseded by Phase 3M.1 safety review):**

**Date:** 2026-12-29 (no live access in Phase 3M)
**Phase 3M verdict:** **Offline P1 implementation and regression complete; live deployment and RC8 packaging NOT performed.** Baseline `3764b77…` (Phase 3L audit). Implemented Klipper compatibility layer (`phase3m_klipper_compat.py` + sitecustomize loader) restoring stock power-loss/continue-print resume and M600/SWAP_RESUME material-break workflow for real pinned RC7 Klipper modules; fixed expected-offline vs real-error health/trial semantics (healthy remains honestly false, infrastructure_ok/trial eligibility separate, expected offline trial commits, rollback defers, real errors/busy/unknown still fail-safe); fixed SAVE_CONFIG `#*#` bltouch z_offset so native `touch_status` matches vendor; resolved source/build Qt-adapter drift by copying/verifying current adapter in rootfs install and keeping old live hash migratable. **No live writes/deployment, no RC8/SWU/IMG packaging.** Live RC7 remains on older Phase 3K overlay until owner-approved deployment. Offline validation: **212 tools tests OK (skipped=1)**, **24 routing-proxy tests OK**, real pinned Klipper loader **49/49 catalog configs OK** (19 new Phase 3M tests). Remaining gaps: physical power-loss/filament/print/thermal/calibration/camera/multi-MCU tests; P2 LIDA/SLR/cloud lifecycle hooks not implemented; V3 SE/KE unsupported, lasers disabled, small-flash fail-closed; `SYSTEM-020` no rebuilt package. **Phase 3M report:** [PHASE3M_P1_RESTORATION_AND_DRIFT_FIX_REPORT.md](PHASE3M_P1_RESTORATION_AND_DRIFT_FIX_REPORT.md); evidence: `artifacts/phase3m/`. **STOP before live deployment or RC8 packaging until owner review.**

---

**Historical Phase 3L audit header (retained for history):**

**Date:** 2026-12-28 (live read-only snapshot 2026-12-27T21:00Z)
**Phase 3L verdict:** **Audit complete; owner review required; NOT APPROVED for RC8.** Branch `phase2d/native-builder-corrections` is synced at `190b64fadc29ca33bb94b9e2dceaeddae45a2390` (verified descendant of `448ff928…`). 113-row feature matrix: 10 PASS, 72 PARTIAL, 13 FAIL, 15 UNTESTED, 1 UNSUPPORTED, 1 INTENTIONALLY_DISABLED, 1 N/A. Confirmed P1 gaps: stock power-loss/continue-print state machine missing (PRINT-011); M600/SWAP_RESUME material-break workflow missing (PRINT-006/010/017); offline registered printer triggers trial rollback (MULTI-009); live Qt adapter stale for F103 64 KiB (SETUP-014/SYSTEM-019); no rebuilt candidate package (SYSTEM-020). P2: LIDA/SLR/cloud lifecycle hooks missing, V3 SE/KE unsupported, lasers disabled, small-flash fail-closed. Fresh offline baseline: 193 tools tests OK (skipped=1), 24 routing-proxy tests OK, 49/49 ready/migrated catalog configs load with real pinned Klipper. No device writes, service changes, reboot, USB operation, G-code/motion/heating, MCU flash, cloud contact, factory reset, RC8 build or feature fix occurred in 3L. Live snapshot: rc7 active, overlay applied, health true, only registered printer slot2 on USB2/7126 ready (owner changed fixture since Phase 3K). **Phase 3L report:** [PHASE3L_AUDIT_REPORT.md](PHASE3L_AUDIT_REPORT.md); matrix: `artifacts/phase3l/feature-parity-matrix.csv`; evidence: `artifacts/phase3l/evidence-index.json`. **STOP: do not implement fixes or build RC8 until owner reviews findings and approves next phase.**

---

**Historical Phase 3F header (retained for history):**

**Date:** 2026-12-24
**Phase 3F verdict:** RC4 is built and offline-validated; physical acceptance is a CONDITIONAL GO under the documented gates, and no public release is authorised. BootGuide uses generated pinned-Klipper v0.14.0 assets for 37/40 card models and 10/10 line-write models, explicitly blocks rows 20/32/35, verifies copied bytes in the routing proxy, and verifies manifest-listed assets before forwarding direct-flash requests to the vendor implementation. The 50-model offline matrix, boot seed and final-image four-instance lab pass; leakage scan has 0 unresolved hits. STM32F042 and SAMD21E15 are confirmed generic (not BootGuide) profiles; upstream-style reduced-feature builds fit but are not enabled, so generic defaults remain fail-closed. **No physical device, USB, printer, MCU or bootloader was touched.**
**Phase 3F report:** [PHASE3F_RC4.md](PHASE3F_RC4.md); matrix: [PHASE3F_BOOTGUIDE_MATRIX.md](PHASE3F_BOOTGUIDE_MATRIX.md); MCU audit: [PHASE3F_MCU_OPTIMIZATION.md](PHASE3F_MCU_OPTIMIZATION.md); acceptance gates: [PHASE3F_ACCEPTANCE_RECOVERY.md](PHASE3F_ACCEPTANCE_RECOVERY.md); evidence: `revival/artifacts/phase3f/`.
**Phase 3E verdict:** RC3 is built and offline-validated; physical acceptance is a conditional GO under the documented gates. Original-UI Generate/Export passed in the isolated original-UI lab with the real local MCU builder (QEMU latency required extra original result polls; vendor `qt-browser` remains a physical gate). The routing proxy RSS growth was fixed (fixed worker pool; flat 58 MB over the final-image lab), the isolated Moonraker timeout was correlated with WSL2 memory pressure, full-tree release integrity/loopback builder ACL/non-world-writable data dirs were added, real-config migration was validated on disposable copies (including the real stock SQLite database), and the legacy MCU quarantine impact was fully mapped (40 BootGuide card + 10 line-write models degraded; Firmware Tools Generate/Export preserved). RC3 adds a conditional minimal-write SWU candidate while retaining the full vendor-descriptor SWU as default. **No physical device, USB, printer, MCU or bootloader was touched.**
**Phase 3E report:** [PHASE3E_RC3.md](PHASE3E_RC3.md); acceptance gates: [PHASE3E_ACCEPTANCE_RECOVERY.md](PHASE3E_ACCEPTANCE_RECOVERY.md); evidence: `revival/artifacts/phase3e/`.
**Prior Phase 3D verdict (retained):** RC2 four-instance lab, real LMDB fixture migration, quarantine, config migration, SWU/stock validation and a 2-hour stability run (one isolated Moonraker 3 s timeout) supported an offline RC2 candidate; physical A/B boot, USB install, procd PID-1 and vendor `qt-browser` remain unvalidated.
**Architecture:** Candidate A selected — original Creality OS/kernel/UI/hardware services plus an independent modern CPython runtime.
**Alternatives:** Debian, Alpine and Buildroot are frozen as fallbacks; no further development without a confirmed blocker.
**Phase 2D verdict:** The native builder is self-contained, cleanup/recovery-safe and continuously monitored. All **12 offline scenarios passed**, external sentinels stayed unchanged, and **one** temporary native STM32F401 build on the approved Ender-3 S1 Plus device succeeded and was removed. Stock services/configs remained continuous; no MCU connection, flashing, G-code, USB export, service cutover or persistent installation occurred.
**Phase 2C verdict (historical):** The builder was hardened and prepared for native ARM64. Build identity is session-scoped (no global latest fallback); physical-flash eligibility requires a verified board-specific profile and remains separate from structural/config validity and actual hardware validation. The Ender-3 S1 Plus F401 size delta is explained by compiler version. Target-equivalent ARM64 coverage is **36/38** with the vendor toolchain (only STM32F042 and SAMD21E15 still exceed flash). Original-UI STM32 and AVR Generate/Export plus a failure-and-recovery run passed offline. The actual combined SquashFS prototype fits the 512 MiB partition with 46.55 MiB headroom. Native ARM64 experiment scripts were prepared and rehearsed offline only; **no physical device writes/execution occurred during Phase 2C**.
**Phase 2B verdict (retained):** Original-UI builder implementation established (32/38 under the x86 Debian lab toolchain); superseded on coverage by the ARM64 vendor-toolchain result.
**Phase 2 verdict (retained):** The original feature was broken in the installed custom V1.11.04 by the legacy `lib` exclusion; the audit and regression report remain valid.
**Phase 1 verdict (retained):** Preservation and recovery planning complete: encrypted backups verified; stock/legacy/revival targets defined; no restore performed; RPMB was unreadable.

## 0. Phase 2D — native builder corrections and conditional physical validation

| Area | State |
|---|---|
| Self-contained runtime | Exact C3 runtime and Phase 2C builder staged in one token-derived owned temporary root; private Python 3.12.16 used from inside that root; no persistent `/mnt/UDISK/sonicpad-runtime` assumption |
| Ownership and cleanup | Canonical token path; existing/symlink/unexpected-parent/mismatched-marker refusal; marker-validated finally cleanup; bounded process-group termination; safe SSH-disconnect recovery |
| Continuous monitoring | Reviewed Phase 0C-5 checks reused for stock process/PID identity, HTTP/UDS, active update detection (passive watcher allowed), printer idle state, memory/disk/root growth, thermal limits, responsiveness and new physical hardware access; monotonic scheduling; one worker |
| Host orchestrator | Dry-run default; explicit `--execute`/`--confirm-execute`; verified SSH host identity; all transfer hashes verified; config hashes before/after; cleanup/recovery verification |
| Offline rehearsal | **12/12 scenarios pass** in isolated ARM64 vendor rootfs/Dropbear environment with real C3 runtime, real builder and pinned source; external UDISK/tmp sentinels unchanged; no owned root/process left |
| Physical execution | **One** temporary native STM32F401 build: 65.959 s wall, 48.336 s compiler CPU, 43.175 °C max thermal, 573 MB max root growth; `klipper.bin` 36,444 B, SHA-256 `39a7fd95…`; temporary root removed |
| Build comparison | Effective `.config` SHA-256 `80835510…` identical to rehearsal; requested config/ELF validation/`.text`/`.data` layout identical; binary hash difference explained by build-identification metadata (23 of 36,444 bytes) |
| Cleanup/continuity | **PASS** — owned root absent; no owned processes; stock config hashes unchanged; stock service identities/ports/UDS continuous |
| Stop conditions | No MCU connection/flashing, G-code, external USB export, touchscreen/nginx change, firmware/bootloader update, service cutover or persistent installation |
| Report / evidence | [PHASE2D_NATIVE_BUILDER_REPORT.md](PHASE2D_NATIVE_BUILDER_REPORT.md); `revival/artifacts/phase2d/` (sanitized summaries; firmware binaries remain private/untracked) |

## 0. Phase 2C — hardening and native ARM64 preparation

| Area | State |
|---|---|
| Build identity | `latest_id` removed; explicit session cookie/ID or one unambiguous legacy client scope; TTL, conflict and stale-export rejection; original frontend compatibility demonstrated |
| Physical-flash eligibility | Separated structural/config/known-board-profile/hardware-validation facts; only Ender-3 S1 Plus F401 8 MHz/64 KiB/USART1 profile matches; arbitrary F401 builds rejected |
| Firmware size | 36,444 B (vendor GCC 6.3.1) vs 43,812 B (Debian x86 GCC 12.2.1); same source/config; `+7,366 B .text` from compiler version; vendor toolchain canonical |
| ARM64 target-equivalent builder | Vendor GCC 6.3.1 / AVR GCC 5.4.0, private Python 3.12.16, vendor `cpp` symlink, pinned ARM64 `elf2uf2` helper, Python tarfile extraction; **36/38 profiles pass** |
| Remaining flash failures | STM32F042 (5,202 B overflow) and SAMD21E15 (7,174 B overflow) under vendor toolchain; no silent feature removal |
| Offline production routing | `get_server_url`-only proxy rewrites compile URL/port to same-origin local builder; CORS/cookies/other methods pass through; 4 proxy tests pass |
| Original UI validation | STM32F401 and AVR Generate/Export passed with manifest/export hash equality; STM32F042 failure toast at 205.0 s, Cancel, then F401 recovery in 32.3 s |
| Combined rootfs prototype | Actual SquashFS **488,062,976 B (465.45 MiB)**, fits 512 MiB with **46.55 MiB headroom**; extraction and post-UDISK-loss F401 regeneration verified |
| Native ARM64 experiment | Device/host scripts prepared with ownership marker, cleanup, hash checks, stock continuity and metric sampling; offline rehearsal completed; **not executed on device** |
| Tests | **19 builder/service tests pass**; **4 routing proxy tests pass**; ARM64 coverage 36/38; x86 reference 32/38 |
| Reports | [PHASE2C_ENGINEERING_REPORT.md](PHASE2C_ENGINEERING_REPORT.md), [NATIVE_ARM64_BUILDER_REPORT.md](NATIVE_ARM64_BUILDER_REPORT.md), [FIRMWARE_SIZE_COMPARISON.md](FIRMWARE_SIZE_COMPARISON.md), [BOARD_ELIGIBILITY_MATRIX.md](BOARD_ELIGIBILITY_MATRIX.md), [COMBINED_ROOTFS_FIT.md](COMBINED_ROOTFS_FIT.md), [NATIVE_BUILDER_TEST_PLAN.md](NATIVE_BUILDER_TEST_PLAN.md) |
| Evidence | `revival/artifacts/phase2c/` — UI screenshots/flow evidence, full tests, proxy tests, size/map evidence, ARM64 coverage/failure logs, rootfs fit/regeneration, native rehearsal |
| Physical device / flashing | **Not performed** — no physical writes, execution, flashing, printer commands, service replacement, reboot or persistent installation |

## 0. Phase 2B — Original UI Firmware Builder (historical)

| Area | State |
|---|---|
| Builder | Implemented under `revival/mcu_builder/`; complete pinned Klipper v0.14.0 source (commit `c9559fa04ec6b11fb1a9a1610903546319fcf310`, archive SHA-256 `ab4d61a9…`), no `lib` exclusion |
| UI integration | Original vendor frontend and `main.qml`; original `/settings/printer/bin/` and `/api/feedback/update_klipper_bin/` request contracts; original Generate/Export UI unchanged |
| STM32F401 result | UI Generate/Export build `4e52e211c5f94db59bc3db20a9940137`; `klipper.bin` 43,812 B; SHA-256 `e81b9a4f…`; export matched; ELF entry `0x8010000` |
| AVR result | Default original UI `Atmega AVR / atmega2560` Generate/Export through the original remote-contract path; `klipper.elf.hex` 125,735 B; SHA-256 `1bccf095…`; export matched |
| Crystal verification | Ender-3 S1 Plus STM32F401: **8 MHz HSE**, verified from Creality F401 board `HSE_VALUE=8000000U` and official prebuilt firmware `PLLCFGR=0x07412A04`; physical-flash eligibility true for that target, not for 12/16/25 MHz or internal clock |
| Regression tests | **15 tests pass**; source/version, family builds, invalid config, missing dependency, low disk, compile failure, cancellation, concurrency/repeat, stale-output, export/tamper tests |
| Full profile coverage | **38 profiles / 32 successful / 6 failed** (STM32F042, ATmega32U4, ATmega328P, ATmega328, ATmega168, SAMD21E15 — pinned v0.14 code size exceeds flash) |
| Storage | Lab builder measured; target active builder ≈707 MiB extracted + 120 MiB archives; runtime + builder + two workspaces ≈1.48 GiB incremental fits UDISK; runtime + builder-source seed fits 512 MiB rootfs with ~55.8 MiB headroom; private toolchain seeds do not fit |
| Remaining limits | No physical flash/boot test; vendor `qt-browser` could not run offscreen (lab uses compatible MyClass), so production vendor-qt click test remains; RP2040 target needs host `g++`/`elf2uf2` helper; production `get_server_url` override and device installation remain; six small-flash profiles cannot fit v0.14 |
| Phase 2B reports | [PHASE2B_ENGINEERING_REPORT.md](PHASE2B_ENGINEERING_REPORT.md), [MCU_BUILDER_TESTED_MATRIX.md](MCU_BUILDER_TESTED_MATRIX.md), [MCU_BUILDER_STORAGE_BUDGET.md](MCU_BUILDER_STORAGE_BUDGET.md) |
| Evidence | `revival/artifacts/phase2b/` — screenshots, `ui-flow-evidence.json`, `builder-tests.log`, `coverage-all-profiles.json`, `storage-measurements.json` |
| Physical flashing | **Not performed / not tested**; owner accepts MCU reflashing as a normal approved maintenance step, but Phase 2B remained offline |

## 0. Phase 2 — original MCU builder audit

| Area | State |
|---|---|
| Mechanism | Local STM32 cross-compilation via Qt `MyClass.compileConfig` + `/settings/printer/bin/`; remote non-STM32 compile via `http://klipper-dev.cxswyjy.com:8070/api/feedback/update_klipper_bin/`; 32 prebuilt known-board firmware assets; one embedded `/usr/share/klipper` tree |
| UI/backend | `qt-browser`, FirmwareTools chunk, `settings/models.cpython-37.so` and `mcu_params.json` are **byte-identical** in official 54.20 and custom V1.11.04 (see [ORIGINAL_MCU_BUILDER_AUDIT.md](ORIGINAL_MCU_BUILDER_AUDIT.md)) |
| Current custom V1.11.04 | Klipper `v0.13.0-656-g4cc47cf5`; `/usr/share/klipper/lib` absent; `/usr/bin/cpp` absent; `readelf` absent (non-fatal) |
| Legacy regression | **Visible UI yes; successful STM32 local compilation no; correct binary no; flash untested.** `rebuild_final.sh` explicitly excluded `lib`; the 1,301 `lib` files remain as `skip-worktree` Git objects but are not in the working tree. See [LEGACY_FEATURE_REGRESSION_REPORT.md](LEGACY_FEATURE_REGRESSION_REPORT.md) |
| Official 54.20 build | Klipper 0.11.0 vendor fork / package 0.1.98; STM32F401 64 KiB/USART1 build succeeded: `klipper.bin` 23,284 B, SHA-256 `4fb8106a…`, ELF entry `0x8010000` |
| v0.13 repair proof | On a disposable copy, restoring `lib` from the local Git objects plus a `cpp` shim made the v0.13 build succeed; `klipper.bin` 34,156 B, SHA-256 `2e78d335…`, version `v0.13.0-656-g4cc47cf5` |
| v0.14.0 prototype | Pinned source `c9559fa0…` tarball SHA-256 `ab4d61a9…`; vendor toolchain + `cpp` shim; STM32F401 build succeeded: `klipper.bin` 36,444 B, SHA-256 `23c75bec…`, ELF entry `0x8010000`; not installed |
| Printer target | Ender-3 S1 Plus: STM32F401 / `stm32f401xc`, 64 KiB bootloader, USART1 PA10/PA9, 250000 baud, 84 MHz core; **8 MHz HSE crystal verified** in Phase 2B (Creality board config + official prebuilt PLL constant), physical-flash eligibility is true for this target; not physically flashed |
| Supported UI families | Embedded JSON has 10 architecture keys; initial dropdown has 5; populated buildable/config choices: AVR (10), ATSAMD (7), LPC176X (2), STM32 (13); ATSAM/PRU/LINUX/SIMU empty; GD32F303 empty; RP2040 interface-only. Only STM32F401 was compiled in Phase 2. See [SUPPORTED_MOTHERBOARD_MATRIX.md](SUPPORTED_MOTHERBOARD_MATRIX.md) |
| Offline storage | Klipper v0.14 source 219 MiB (zstd 16 MiB); ARM toolchain 365 MiB (75 MiB compressed); AVR 123 MiB (29 MiB compressed); prebuilt assets 983,354 B. UDISK has ~5.94 GiB free |
| Update policy | Every future Klipper host release must ship matching MCU source + lib + toolchain/cpp + version metadata + offline build matrix, with the original UI/Qt contract preserved; see [MCU_BUILDER_ARCHITECTURE.md](MCU_BUILDER_ARCHITECTURE.md) |
| Physical flashing | **Not performed / not tested**; owner accepts MCU reflashing when separately approved, but Phase 2 performed only offline builds |

### Phase 2 deliverables

- [ORIGINAL_MCU_BUILDER_AUDIT.md](ORIGINAL_MCU_BUILDER_AUDIT.md)
- [LEGACY_FEATURE_REGRESSION_REPORT.md](LEGACY_FEATURE_REGRESSION_REPORT.md)
- [MCU_BUILDER_ARCHITECTURE.md](MCU_BUILDER_ARCHITECTURE.md)
- [SUPPORTED_MOTHERBOARD_MATRIX.md](SUPPORTED_MOTHERBOARD_MATRIX.md)
- [OFFLINE_FIRMWARE_GENERATION_TEST.md](OFFLINE_FIRMWARE_GENERATION_TEST.md)

The Phase 1 preservation and recovery record follows and remains in force.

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
- **MCU builder regression (Phase 2):** current custom V1.11.04 lacks `/usr/share/klipper/lib`; it also lacks `cpp` required by Klipper v0.13/v0.14. The original STM32 Generate path is therefore not operational despite visible controls.
- **MCU builder update policy:** each future Klipper host release must ship its matching MCU source tree, library headers, toolchain/`cpp` environment, version metadata and offline build tests; no remote-service dependency.
- **Firmware deployment / factory-reset seed:** not authorized; MCU reflashing is accepted as a separately approved maintenance operation but was not performed in Phase 1 or Phase 2.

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
| Printer integration plan | **DONE** (Phase 1; not executed) |
| Original MCU builder audit | **DONE** (Phase 2; UI/Qt/backend/remote/prebuilt/source) |
| Legacy feature regression verdict | **BROKEN for current custom STM32 local compile**; official 54.20 and repaired v0.13.0 build offline; v0.14.0 prototype builds for STM32F401 |
| Phase 2B builder implementation | **WORKING PROTOTYPE** — 38 profiles, 32/38 full-coverage builds pass; original UI Generate/Export and simulated USB hash verification demonstrated |
| Phase 2B physical flash eligibility | **STM32F401/8 MHz verified** (8 MHz crystal evidence); no physical flash or boot test performed |
| Phase 2B target-device installation | **NOT STARTED** — device service wiring, `get_server_url` override, target toolchain/RP2040 host helper and rootfs seed install remain future work |
| Phase 2C builder hardening | **DONE OFFLINE** — session-scoped identity, board-specific eligibility, compiler-size explanation, targeted routing proxy, 19 builder/service + 4 proxy tests |
| Phase 2C ARM64 target-equivalent coverage | **DONE UNDER QEMU** — 36/38 profiles with vendor GCC 6.3.1; only STM32F042 and SAMD21E15 fail flash; no physical CPU execution |
| Phase 2C combined rootfs fit | **MEASURED** — 488,062,976 B, fits 512 MiB with 46.55 MiB headroom; extraction and post-UDISK-loss regeneration verified |
| Phase 2C native physical experiment | **PREPARED, NOT AUTHORIZED/RUN** — scripts, ownership/cleanup, metrics, stock continuity and offline rehearsal complete |
| Physical restore / flash / bootloader operation | **NOT AUTHORIZED for Phase 1 recovery; not attempted** |
| Future Revival deployment | **NOT STARTED** |

**Phase 2C conclusion:** the builder is hardened for session identity, board-specific flash eligibility, canonical vendor-toolchain size behavior, target-equivalent ARM64 use, same-origin offline UI routing and a fitting combined rootfs seed. Native physical execution remains prepared but unperformed. Only the Ender-3 S1 Plus STM32F401 8 MHz board profile is structurally/profile eligible; actual hardware validation remains false.

**Phase 2B conclusion (retained):** the original MCU generation feature has a working offline implementation and an end-to-end original-UI demonstration; six small-flash profiles failed under the x86 Debian lab toolchain. Physical flashing, installation and live cutover remain unperformed.

**Phase 2 conclusion (retained):** the installed custom V1.11.04 did not successfully generate STM32 firmware as installed. The builder is not installed on the device.
