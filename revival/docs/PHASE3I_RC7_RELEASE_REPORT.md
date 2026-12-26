# Phase 3I — RC7 release report: transactional activation, overlay migration and TLS trust

**Date:** 2026-12-26 (Europe/Berlin)
**Baseline commit:** `62bc0cfe52d5e78e935c66e3d99b359a308a480a`
**Release:** `1.0.6.54.27-rc7` (SWU version `1.0.6.54.27`)
**Status:** offline build, final audit and regression suites **PASS**; **OFFLINE GO for
separately-approved physical validation only**. No device was modified, flashed,
rebooted or reset.

> **Post-physical-validation addendum (2026-12-26):** the original RC7
> artifacts built at `deda4ec` **failed physical acceptance**. The overlay
> migration generated eight guarded init scripts with the guard placed before
> the shebang (and an incorrectly nested legacy exec target), causing
> `Exec format error`; the runtime trial rolled back to rc4, whose
> routing_proxy module also rejected the new unconditional `--ota-isolation`
> flag. Under explicit owner authorization the live device was recovered in
> place and reached a healthy RC7 state, and the source generators and
> regression tests were corrected in the follow-up commit. The original RC7
> images were not rebuilt and remain historical defective artifacts.
> See [PHASE3I_RC7_PHYSICAL_RECOVERY_REPORT.md](PHASE3I_RC7_PHYSICAL_RECOVERY_REPORT.md)
> and `rc7-physical-recovery-summary.json` for details.

## 1. RC6 physical audit findings that RC7 fixes

The read-only physical audit of `spad-d399` (192.168.178.70) during RC6 printing is
preserved in the operator evidence outside the repository. Its material findings were:

1. `current -> releases/rc4` while `releases/rc6` was staged. Klipper, Moonraker and the
   routing proxy ran from `rc4`; the health report also said `current=rc4`.
2. `/overlay/upper/etc/init.d/sonicpad-routing-proxy` was the old 1,048-byte RC4 copy
   (`11712d31…e5943d`), not the audited RC6 1,064-byte lower script
   (`e3dcc717…796c2`). It had no `--ota-isolation`, the live proxy PID 3658 had no flag,
   and its rc4 `routing_proxy.py` had zero OTA-isolation markers. Static marker, hosts
   sink and ThingsBoard redirects were present, but enforcement was inactive.
3. Eight guarded Klipper/Moonraker init files, `runtime_boot.sh`, health/config hotfix
   paths and the Qt JS/template also existed in the shared overlay. Nine of twelve checked
   init scripts differed from the audited RC6 rootfs; the functional 300-second gates
   still passed.
4. The booted root was slot A (`bootA`/`rootfsA`, p7) after a USB SWU from RC4 on slot B.
   The stock descriptor's `now_B_next_A` branch writes slot A and boots it. The RC6
   acceptance text wrongly said slot A legacy V1.11.04 survived; it cannot survive that
   update. Minimal-write omits only U-Boot, not the slot switch.
5. The active print finished normally during the audit (`complete`, SD position 672692 =
   file size). No print or MCU action was taken. RC6 evidence remains historical.
6. Moonraker v0.11.0+985c1d0 logged repeated TLS certificate failures on outbound GitHub
   announcement feeds. The stock rootfs CA store had 173 certificates and lacked current
   public roots (for example the Let's Encrypt chain used by `github.io`). The modern
   certifi 2026.11.20 bundle was already inside the runtime but Tornado's default
   `ssl.create_default_context()` did not use it. RC6's generated Moonraker procd
   environment omitted the CA override present in the older overlay template.

## 2. RC7 architecture changes

### 2.1 Transactional runtime activation

`revival/tools/phase3_runtime_manager.py` adds `boot_activate()` and the
`boot-activate` CLI. `runtime_boot.sh` still installs/verifies the seed archive, then
selects it before services start:

- `seed` remains responsible only for verified install/repair.
- `boot_activate` activates the seed even when an older valid release (rc4) is `current`.
  It reuses `phase3_release.activate_release`: atomic pointer order
  `.phase3-pending` → `previous=old current` → `current=target` → anchored
  `.phase3-trial` → remove pending. No service restart is performed at this stage.
- Services start from `$CURRENT` only after the active pointer is verified. The
  `runtime-ready` marker reports the actual active release.
- The health supervisor keeps its existing commit-after-consecutive-healthy-samples and
  rollback-on-timeout/failure behavior. The trial remains anchored to the target
  manifest SHA-256.
- A rolled-back or explicitly rolled-back candidate writes
  `.phase3-activation-rejected` with release, manifest anchor, fallback and timestamp.
  The next boot stays on the verified fallback instead of retrying the same failed
  manifest forever. A different manifest or an explicitly approved `activate` clears
  the rejection and starts a new trial.
- Runtime pointer rollback deliberately does not reinstall stale overlay files: the
  booted lower rootfs is still the newer read-only image. Overlay transaction backups
  remain available for separate manual recovery.

### 2.2 Version-aware persistent overlay migration

New `revival/tools/phase3h_overlay_migration.py` is copied into the rootfs and into the
RC7 lower init flow:

- New lower `/etc/init.d/sonicpad-runtime` runs the migrator **before**
  `/usr/lib/sonicpad/runtime_boot.sh` or any old overlay shell code. The new init path
  was never in the old overlay, avoiding the chicken-and-egg shadowing problem.
- `write_manifest()` runs after every RC7 rootfs patch/hotfix. It pins canonical lower
  bytes+mode and desired effective overlay bytes for 18 firmware-managed paths. It also
  embeds the exact historical RC4/RC6 upper SHA-256 values observed on the device.
- All writes use temp file + fsync + atomic replace through the **merged** overlay path
  (copy-up), the mechanism already validated physically. RC7 never unlinks
  `/overlay/upper` files behind the mounted overlayfs and never creates whiteouts.
- Each changed legacy upper file is copied to
  `/mnt/UDISK/sonicpad/overlay-backups/<rootfs-version>-<UTC>-<pid>/files/<rel>` and
  hashes are verified before the write. `manifest.json` plus
  `state/overlay-migration.json` record `in_progress` → `applied` or `rolled_back`.
- A multi-file update is all-or-nothing: any write/verification failure restores every
  changed merged path from backup, verifies the old hashes, and records `rolled_back`.
  A reboot during `in_progress` restores the backup before retrying on the next boot.
- The manifest is versioned (`rootfs_version=1.0.6.54.27-rc7`,
  `runtime_version=rc7`) and bound to its own SHA-256. An already-applied matching ledger
  is a verified no-op. Unknown upper hashes are preserved and reported as conflicts;
  required boot files fail closed rather than being overwritten.
- The eight shared Klipper/Moonraker scripts retain the audited slot-A compatibility
  guard prefix (`/usr/lib/sonicpad/legacy-a-init/<name>`) in their overlay payload.
  Slot-A fallback payloads are never modified. Other firmware paths are updated with
  their canonical RC7 bytes.
- The migration set is strictly firmware system paths. It contains no
  `/mnt/UDISK/printer_config*`, Moonraker database, log, `.crealityprint/upload` or
  G-code path. Existing Moonraker config migration and virtual_sdcard reconciliation
  remain separate, backed-up operations. Klipper v0.14.0+c9559fa, Moonraker
  v0.11.0+985c1d0, the validated Qt bridge, MCU builder and original UI assets are
  preserved; only the boot script infrastructure and Moonraker CA environment change.

### 2.3 Moonraker TLS trust without disabling verification

`phase3_rootfs.patch_one_init()` now emits for all four Moonraker instances:

```text
SSL_CERT_FILE=$CURRENT/site/moonraker/certifi/cacert.pem
REQUESTS_CA_BUNDLE=$CURRENT/site/moonraker/certifi/cacert.pem
```

The certified bundle is the already-shipped certifi **2026.11.20** store inside the
versioned runtime: 223,646 B, SHA-256
`bb92c6ac31c92f4f553bffd6bf093db02c858c23e111b0b4df9bafa3fdbe00d1`, 113 roots.
No `CERT_NONE`, unverified context, `verify=False` or hostname-check disabling was
added. Klipper's environment is unchanged.

Reproduction performed offline against a public endpoint (read-only network check):

- stock RC6 rootfs CA file → `verify error:num=20:unable to get local issuer certificate`;
- pinned certifi bundle → `Verification: OK`, `Verify return code: 0 (ok)`.

### 2.4 A/B slot semantics and rollback contract

`phase3_swu.py` now parses the generated `sw-description` and records machine-checked
`slot_effects` in both SWU manifests. `phase3h_phoenix_img.py` verifies both embedded
env copies still select `bootA`/`rootfsA`/`mmcblk0p7` and records overwrite semantics.

| Start state | USB SWU branch | Written by full SWU | Written by minimal SWU | Result |
|---|---|---|---|---|
| `bootA` | `now_A_next_B` | bootB + rootfsB + official U-Boot | bootB + rootfsB only | boots B/p8; A retains prior project release |
| `bootB` | `now_B_next_A` | bootA + rootfsA + official U-Boot | bootA + rootfsA only | boots A/p7; B retains prior project release |

There is no automatic boot fallback. The honest rolling contract is **one previous
project release** retained in the untouched alternate slot plus the runtime
`current`/`previous` trial pointers on shared UDISK. Legacy V1.11.04 is not preserved
by a stock SWU from slot B and cannot be restored by an ordinary RC7 SWU or the
PhoenixSuit IMG. The standalone IMG overwrites both slots with RC7 and boots A;
it is factory/recovery-only and carries no previous-slot rollback. On the audited live
device slot A already contains RC6 and the legacy fallback is already gone; RC7 does
not pretend otherwise or try to re-create it. RC6 acceptance/plan/report/audit documents
now begin with an erratum pointing here.

## 3. Regression tests

New `revival/tools/test_phase3i_rc7_architecture.py` (11 tests) reproduces the actual
failure using the real tracked old routing-proxy init whose SHA-256 is the observed
live overlay hash `11712d31…e5943d`:

- migration replaces the stale overlay routing proxy with the RC7 lower script carrying
  exactly one `--ota-isolation`; old bytes are backed up and ledger/verification pass;
- a guarded Klipper/Moonraker overlay script gets the new body behind the retained slot-A
  guard and legacy payload stays unchanged;
- old overlay `runtime_boot.sh` is reconciled; printer config and G-code fixtures remain
  byte-identical;
- re-run is `already-applied`; explicit rollback restores exact old hashes;
- unknown upper hash is preserved and fails closed without backup/writes;
- interrupted `in_progress` transaction is restored from backup before a clean retry;
- tampered managed set is refused;
- boot activation switches valid rc4 → rc7 with anchored trial, commits, and becomes a
  no-op on next boot;
- failed trial/rollback records rejection; next boot stays rc4 instead of looping;
  explicit activation clears rejection; explicit rollback also prevents automatic retry;
- RC7 boot installer requires the validated RC6 hotfix stage and produces an init that
  runs migration before runtime_boot, with active-release verification in runtime_boot;
- all four Moonraker slots receive both CA variables and modern bundle path, no
  verification-disabling setting, Klipper env untouched;
- SWU slot metadata truthfully reports from-boot-B overwrites A even for minimal.

Final test runs under WSL Ubuntu (Python 3.14.4):

- `PYTHONPATH=. python3 -m unittest discover -s tools -p 'test_*.py' -v`:
  **150 tests, OK** (139 prior + 11 new).
- `PYTHONPATH=. python3 -m unittest -v tests.phase2b.test_routing_proxy`:
  **24 tests, OK**. The real routing-proxy module in the runtime bundle is unchanged.

## 4. RC7 artifacts and independent offline audit

Built with `revival/tools/phase3_build_rc7.py` from the pinned 1.0.6.54.20 inputs,
frozen BootGuide stage, official recovery template, and Klipper/Moonraker/builder
runtime pins. Inputs were staged into WSL ext4 for the build because DrvFS sendfile
returned ENOMEM on the first attempts; content hashes of the staged inputs were verified
identical before building.

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| `rc7.sqsh` | 490,405,888 | `a439ed6a656e745c4ce6900c7d94db95036d49caa0e0718f86eecf75a2dbf666` |
| `release-rc7.tar.gz` | 103,284,218 | `f2d2e65f3d04b2f20c7045c9adb1494ed6f7c617401e871ef12c6ef793d8e660` |
| Full `t800-sonic_lcd-ab_1.0.6.54.27.swu` | 502,395,392 | `8e191c101201de3d9336fdecc70233fae50328907572643ffb97db662395963b` |
| Minimal `t800-sonic_lcd-ab_1.0.6.54.27.swu` | 501,379,072 | `cf47a1013187820a7190a76025f3fe6dd49b41d9b285266433fcfbf217e7212f` |
| `t800-sonic_lcd_uart0-1.0.6.54.27.img` | 1,010,221,056 | `8e85f62d53b9f09dfd9471ae34fa4b7a354403b2da6e2ee6b52edbce98d3b56e` |
| Full `config.ini` | 195 | `c2a40b18ddf61d38964e96c830577e4951fa74967bf7679dac930b651e1898d6` |
| Minimal `config.ini` | 195 | `7451e1ec9db2cd5db06c3890f2e2930ae02165b2fdbe373a20d3f846c0c3c220` |

The raw RC7 private bundle is outside Git at
`artifacts/phase3c/private/rc7/` (2.5 GiB, 14 `SHA256SUMS` entries verified after copy).
As with RC6, raw firmware images are not committed to the repository. Sanitized small
evidence is committed under `revival/artifacts/phase3i/`:

- `rootfs-rc7-manifest.json`, `swu-rc7-manifest.json`,
  `swu-rc7-minimal-manifest.json`, `img-rc7-manifest.json`;
- `rc7-final-audit.json`, `rc7-release-scan.json`, `rc7-release-scan.log`;
- `rc7-release-summary.json`, `rc7-artifact-checksums.sha256`.

Final audit (`phase3i_rc7_audit.py`) **ok=true**, schema
`sonicpad-phase3i-rc7-final-audit/1`, on a freshly `unsquashfs`-extracted RC7 rootfs:

- all four actual package files match manifests and the same rc7 SquashFS hash is
  embedded in both SWUs and both IMG rootfs slots;
- both SWUs pass stock `swupdate --check` inside the official rootfs
  (`successfully checked`); full has awuboot, minimal does not;
- actual SWU descriptor slot branches and actual IMG embedded env copies (bootA/rootfsA/
  p7) match their recorded metadata and overwrite policy;
- marker rc7, schema labels, boot architecture, 18 managed overlay entries and guarded
  payloads, old routing-proxy hash recognition, 11×300-second gates, normalized health
  matcher, Qt/virtual_sdcard payload pins, 18 BootGuide assets+2 dirs, 32 quarantine
  files and OTA lower controls all pass;
- four Moonraker env scripts trust the pinned 223,646-byte bundle; no verification
  disabling appears.

Release scan (`phase3d_release_scan.py`, regex extended for `phase3[g-j]` workspaces):
**ok=true**, 21,703 files scanned of 21,748, 45 large files skipped, 0 unresolved hits.
Five known benign stock private-key-format hits are unchanged vendor cryptography/SSH
constants/binaries; zero build workspace paths remain in rootfs.

## 5. Not performed / remaining gates

No live-device action was taken. The RC6 physical print completed normally during that
earlier audit. Installing RC7 still requires explicit owner approval for the exact
artifact path and target, followed by the physical acceptance gates in
`PHASE3I_RC7_RELEASE_PLAN.md`: confirm boot slot transition and previous project slot,
active runtime `rc7`, overlay ledger/backups and effective guarded init hashes, live
routing-proxy cmdline includes `--ota-isolation`, no current Moonraker TLS errors,
print/health/UI/Klipper/Moonraker/MCU status, and only separately approved rollback or
TLS live-network probes.
