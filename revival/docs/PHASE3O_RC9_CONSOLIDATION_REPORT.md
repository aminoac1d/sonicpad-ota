# Phase 3O — RC9 consolidated private firmware report

**Date:** 2026-12-31 UTC

**Baseline:** branch `phase2d/native-builder-corrections`, commit
`26d4e34dc4852d184d7baa8d9952ee4d81093445`

**Candidate:** `1.0.6.54.29` / `rc9` (`1.0.6.54.29-rc9`)

## Verdict: **PRIVATE RC9 CANDIDATE READY FOR OWNER REVIEW AND SEPARATELY APPROVED INSTALLATION**

RC9 was built from the official Creality SonicPad `1.0.6.54.20` rootfs and
pinned Klipper/Moonraker `v0.14.0` runtime, with every proven Phase
3I/J/K/M/M.1/M.2 and Phase 3N-C correction folded into the image. Both USB SWU
variants and the standalone PhoenixSuit/IMAGEWTY v3 recovery IMG passed the
offline audit and stock `swupdate --check`.

**No physical RC9 install, boot, reboot, print, flash or public release was
performed.** The verified private packages are ready for the owner's
separately approved installation review. The live device was not contacted
during Phase 3O.

## 1. Owner acceptance context and historical RC8 status

The owner reports **successful real printing** ("الطباعة جيدة") and a
**successful reboot** on the repaired live RC8. This is recorded as
owner-confirmed behavior, not a fully instrumented print or reboot acceptance
test: duration, model, G-code, peripheral coverage and independent logs were
not established for that owner run.

The original RC8 artifact failed its initial physical acceptance and remains a
**defective historical artifact**. Its live repair (`3ae1bf1`) and activation
(`40e5db0`) corrected the overlay bootstrap/helper closure and service restart
state machine and restored the full stack. The unexplained roughly 12-second
slot-2 service restart in the first stability window was not assigned a root
cause and is not hidden or claimed resolved. The second 15-minute window
passed all 18 strict checks. RC9 must not be treated as having inherited a
physical acceptance pass from RC8.

## 2. What RC9 consolidates

RC9 embeds in the read-only rootfs/release seed what previously required
SSH/live hotfixes:

* **Phase 3I/J/K:** transactional boot activation/versioned overlay, Qt bridge
  compatibility, BootGuide assets and preset reconciliation, native
  multi-printer/discovery/status compatibility and batch/safety guards.
* **Phase 3M/M.1:** Klipper compatibility loader, `M600`/`SWAP_RESUME`,
  expected-offline vs genuine-failure health semantics, transactional
  power-loss policy code shipped **disabled**, SLR/LIDA motion blocked and
  cloud reporting disabled.
* **Phase 3M.2:** local Klipper event bridge, local-only Moonraker
  history/timelapse adapters (`/server/history/list_objs`,
  `printerN_totaltime`, `saveFramesZip` fix), stock tool/compress compatibility
  and local spool.
* **Phase 3N-B/N-C:** trusted immutable `/rom` manifest/payload/helper
  bootstrap; read-only mount, release-marker, canonical/payload and guarded
  shebang validation; atomic copy-up with backup/rollback, interrupted
  transaction recovery, idempotence and unknown-content refusal; helper
  closure for `phase3k_multiprinter.py` and
  `moonraker_compat/sitecustomize.py`; stale-UDS-safe service control, bounded
  proven-stopped recovery, honest pending markers, 180-second trial default,
  and atomic `runtime-ready` refresh on both trial commit and rollback.
* **RC8→RC9 upgrade compatibility:** the RC8 generated/repaired
  `health_supervisor.py` (`ea36cff5…`) and `runtime_boot.sh` (`5b5f081f…`)
  hashes are explicitly accepted as reviewed previous managed shadows. Without
  them the RC9 migration correctly failed closed over a repaired RC8 overlay.
* **Preserved behavior:** original vendor UI/static assets, nginx/backend
  configuration, kernel/U-Boot, printer configs/calibration/history paths,
  OTA isolation and hosts sink, TLS CA bundle with verification enabled,
  BootGuide assets and legacy MCU quarantine (32 assets), V3 SE/KE
  unsupported, and small-flash capacity failures remain explicit.

Audit evidence includes 20 rootfs check groups:
`release_marker`, `rc9_boot_architecture`, `managed_overlay_manifest`,
`trusted_lower_bootstrap_closure`, `rc8_repaired_overlay_upgrade_compatibility`,
`rc9_overlay_bootstrap`, `rc9_service_and_trial_lifecycle`,
`ota_isolation_lower_routing_flag`, `moonraker_tls`, `validated_payloads`,
`phase3m_klipper_compat`, `phase3k_multiprinter_compat`,
`phase3m2_local_bridge`, `recovery_defaults`, `startup_wait_gate`,
`health_normalized_matcher`, `ota_isolation`, `bootguide_assets`,
`legacy_mcu_quarantine`, `user_data_boundary`.

## 3. Build inputs

Reproducible command (private inputs remain outside Git):

```text
python3 revival/tools/phase3_build_rc9.py \
  --runtime <private>/runtime-bundle-c3.tar.gz \
  --builder <private>/mcu_builder \
  --official-rootfs <private>/official-1.0.6.54.20 \
  --official-swu-dir <private>/swu \
  --bootguide-assets <private>/bootguide-stage \
  --recovery-template <private>/recovery-template.img \
  --work <private>/rc9-build
```

Pinned inputs: runtime bundle
`b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`
(Klipper/Moonraker `v0.14.0`, commit
`c9559fa04ec6b11fb1a9a1610903546319fcf310`), official kernel
`f2c44754…`, U-Boot `75cafea0…`, `sw-description` `fc0d1a75…`,
BootGuide manifest `66642e11…` (20 files, 2 directory assets, 50 models),
recovery template `d9247da6…`. Build time: 281 s; host WSL Ubuntu x86_64;
ARM64 chroot with vendor Python 3.7 and staged Python 3.12.

## 4. Private firmware packages

Private bundle: `H:\Ai projects\SonicPad\artifacts\phase3c\private\rc9`
(outside Git, `SHA256SUMS` present). Historical RC8 and earlier bundles were
not modified.

| Artifact | Bytes | SHA-256 |
|---|---|---|
| `full/t800-sonic_lcd-ab_1.0.6.54.29.swu` | 502,518,272 | `1d14e831a37dd6800b1b70ae8a378faba04f221f9b619786a9e022571bd9b6da` |
| `minimal/t800-sonic_lcd-ab_1.0.6.54.29.swu` | 501,501,952 | `4b7790f6aa8a04d0d63de3e3855ac2c3f87c7ad5a29dc1df35bda6656acb96c8` |
| `img/t800-sonic_lcd_uart0-1.0.6.54.29.img` | 1,010,466,816 | `91f0363056dfedd3a747fc5dcd48a05d0ad0037f6685651ba4c19c43e041aa06` |
| `rootfs/rc9.sqsh` | 490,528,768 | `b4af7691778e8e13d020653bc38403d5f4ee391b8c8c9769b7eb1668a0209c07` |
| `rootfs/release-rc9.tar.gz` | 103,284,691 | `efd24f8121cecd049efbe987da449bf7ae1b0d0a37304ec71569182e658205c6` |

SWU MD5s: full `c19818406031ae3be94d8c48641773e8`; minimal
`9075d1986b45b02a4663a0ff565090b1`. Config.ini hashes: full `1ccde591…`,
minimal `90cbc22c…`.

## 5. Package verification

* **Final audit:** `ok: true`, schema `sonicpad-phase3o-rc9-final-audit/1`.
  SquashFS identity matches all manifests (`b4af7691…`); release archive and
  embedded seed archive match (`efd24f81…`); release marker is
  `1.0.6.54.29-rc9`/`rc9`; no stale RC7/RC8 seed is shipped.
* **USB SWUs:** both stock `swupdate v2019.11.0 --check` runs returned `rc=0`
  with `successfully checked`; embedded rootfs hash/bytes, `sw-description`
  version, descriptor slot effects and full/minimal U-Boot semantics verified.
  Full writes U-Boot; minimal omits only the `awuboot` entry.
* **PhoenixSuit IMG:** 41 entries, 8 V-checksums valid, 2 env CRCs valid,
  26 immutable segments verified, 1024-byte entry and 4096-byte EOF
  alignment, rootfs fits 512 MiB partition. Both rootfs slots and both boot
  slots are overwritten; embedded env targets slot A (`mmcblk0p7`).
* **Release scan:** 21,764 files scanned, 45 large files skipped (documented
  in scan JSON), **0 unresolved hits** in all six categories. Expected
  vendor crypto-library pattern hits remain in the raw scan and are not
  unresolved leakage. Build workspace paths are not present.

## 6. Rehearsals and tests

| Check | Result |
|---|---|
| Tools suite | **263 tests OK, skipped=1** |
| New RC9 tests | **4 OK** (wrapper/schema, RC8 shadow acceptance, installer marker/schema) |
| Routing-proxy | **24 OK** |
| Real pinned Klipper catalog | **49/49 OK** |
| RC9 overlay cases | **6/6 OK**: clean empty upper, RC7 packaged overlay (12 changed), Phase3K live overlay (12), RC6 packaged overlay (4), RC4 live routing proxy (1), unknown custom upper refused fail-closed |
| Captured failed-RC8 shadowed bootstrap | **15/15 checks OK**, 17 changes, lower-source ledger, rollback and idempotence |
| Repaired-RC8→RC9 upgrade | **OK**, 5 changes (manifest + RC8→RC9 health/runtime_boot payload and managed files), verify OK, second apply `already-applied` |
| Runtime: factory-empty seed/stale ready | **OK**, boot 294.174 s, cold reboot 159.967 s, current `rc9`, no trial |
| Runtime: RC7 live overlay→RC9 | **OK**, boot 373.007 s, rollback to RC7 + rejected-once marker, reboot 215.936 s stayed RC7 |
| Runtime: RC4 fallback→RC9 | **OK**, boot 370.350 s, rollback to RC4, reboot 214.214 s stayed RC4 |
| Runtime: RC8 fallback→RC9 | **OK**, boot 381.934 s, rollback to RC8 + rejected-once marker, reboot 212.065 s stayed RC8. Initial combined RC7+RC8 preinstall hit the harness 300 s timeout; preserved in `runtime-rehearsals-with-harness-timeout.json`, rerun with the RC8 seed only and a 600 s preinstall budget |
| Isolated ARM64 service lab | **OK** in `unshare -n` loopback-only namespace: simulated host MCU + Klipper ready + **all four Moonraker instances** (7125–7128), history/list/list_objs, files/list, webcams/list, objects query, and real print start→paused→printing→cancelled |

**Lab limitations (disclosed, not converted to PASS):** the isolated lab did
not launch the vendor Django backend/nginx/original UI browser or exercise
builder Generate/Export; those remain static-audited and require
owner/device validation. The one-simulated-MCU/four-Moonraker lab does not
replace multi-MCU/real hardware testing.

## 7. Slot effects and installation policy

The shared persistent overlay is **not independently preserved by A/B**.
Starting on current **slot A** (live device state at time of planning):

* **Full stock USB SWU:** writes inactive slot **B** (overwrites RC7, retains
  RC8 raw slot A), writes U-Boot, and switches boot to B.
* **Minimal-write SWU:** identical slot switch and rootfs/kernel writes but
  omits only the U-Boot write.
* **PhoenixSuit IMG:** factory/recovery image; overwrites **both** slots and
  boots slot A. It is not the normal update path and has no slot rollback.
* No automatic boot-slot fallback is assumed; rollback contract is one
  previous project runtime release via shared UDISK `current`/`previous` plus
  the untouched alternate slot, not legacy V1.11.04.

## 8. Remaining gates before physical RC9 acceptance

1. Owner review/approval of the exact private bundle and artifact hashes.
2. Verify device idle/cold, no active print, current slot, backups and
   recovery/FEL readiness before any USB update.
3. Install one owner-approved RC9 USB package only after review; require
   runtime commit/health, native service start, MCU/Klipper, UI, existing
   printer data/history, multi-printer/offline handling, TLS/OTA isolation
   and a supervised real print plus reboot persistence.
4. Factory-reset/reseed and PC/FEL IMG recovery are separate destructive
   approvals.
5. Continue monitoring for recurrence of the previously observed unexplained
   RC8 slot-2 service restart; do not claim it resolved.

No new cloud, camera, SLR/LIDA/AI motion, power-loss auto-recovery,
multi-MCU, V3 SE/KE, or legacy-version capability is claimed.
