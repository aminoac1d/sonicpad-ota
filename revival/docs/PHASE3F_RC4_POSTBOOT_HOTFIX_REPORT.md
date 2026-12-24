# Phase 3F — RC4 post-boot hotfix report

**Date:** 2026-12-24  
**Branch:** `phase2d/native-builder-corrections`  
**Plan:** commit `75ed184` ([PHASE3F_RC4_POSTBOOT_HOTFIX_PLAN.md](PHASE3F_RC4_POSTBOOT_HOTFIX_PLAN.md))  
**Source fix:** commit `2cfe9d8`

## 1. Result

**PASS.** The two RC4 first-boot defects are fixed in source and in a
persistent slot-B runtime repair that survived two owner-approved clean
reboots. After the final reboot, **all services auto-started without any
manual start** and the health supervisor reported `healthy:true`,
`verify_ok:true`, `failure_streak:0`, `trial:null`, and freshness `1` for
builder, proxy, Klipper slot 1 and all four Moonraker slots.

The live hotfix did not flash a new SWU, FEL, USB or printer MCU. Slot A's
raw partitions are byte-identical to the preserved legacy backup. Because
the writable overlay is shared by both slots, the live repair also installs
byte-exact legacy slot-A init scripts and a slot-aware guard so slot A is
not changed by the RC4 overlay overrides.

The next reproducible USB release, **RC5 / 1.0.6.54.25**, was built offline
with the permanent fixes. It passed stock `swupdate --check` for full and
minimal variants, all private checksums match, and its rootfs contains the
fixed files. **RC5 was not flashed in this task.**

Machine-readable evidence:
[rc4-postboot-hotfix-validation.json](../artifacts/phase3f/rc4-postboot-hotfix-validation.json).

## 2. Defects and root causes

### 2.1 First-boot service startup race

On the first RC4 boot only Moonraker slots 3/4 auto-registered. Slots 1/2,
Klipper slot 1, builder, routing proxy and health had empty procd
registrations; manual `/etc/init.d/<name> start` immediately succeeded for
all of them.

`/tmp/booting_state` was written at 16:24:04 +0100, `runtime-ready` at
16:24:48 +0100, and Moonraker slots 3/4 logged at 16:25:01 +0100. The init
scripts polled `runtime-ready` for only **60 seconds** and returned without
calling `procd_open_instance` on timeout; procd does not retry a start that
returned without an instance. The wait bound was the root cause, not a
missing config or runtime archive.

### 2.2 Health supervisor false-negative

With all four Moonraker ports reachable and `verify.ok=true`,
`health.json` was `healthy:false` with freshness `0` for all four Moonraker
slots and the error `no fresh active-release process for moonraker_slot_N`.

The init scripts pass `-c /mnt/UDISK//printer_config[m]/moonraker.conf`
(double slash), while `printer_state.slot_info()` canonicalizes the expected
config to `/mnt/UDISK/printer_config[m]/moonraker.conf` (single slash).
`health_supervisor.moonraker_matcher()` used raw byte membership, so it never
matched any live Moonraker development. `trial` was null, so no rollback was
attempted.

### 2.3 Shared-overlay slot-A impact discovered during the fix

`/etc/rc.common` and `/overlay/upper` are shared by both slots. Legacy slot A
has its own `/etc/rc.d/S55klipper_service*` and `S55moonraker_service*`
symlinks. Patching only `/etc/init.d` in the overlay would therefore shadow
slot A's init scripts with RC4 wrappers, silently changing the preserved
fallback slot.

The actual legacy scripts were extracted from the decrypted Phase 1 rootfsA
backup after verifying the backup image SHA-256 equals `71341330...d9b6`.
They differ from the reference official rootfs scripts (for example legacy
`klipper_service` is 3,201 bytes, SHA-256 `48d2c791...3cf3`). They are
committed under `revival/tools/phase3f_legacy_a_init/` with their exact
hashes for reproducible delegation.

## 3. Implemented fixes

| File | Change |
|---|---|
| `revival/tools/phase3_rootfs.py` | `RUNTIME_WAIT_SECONDS = 300`; generated klipper/Moonraker init scripts wait up to 300s for `runtime-ready` |
| `revival/tools/phase3_assets/etc/init.d/sonicpad-builder`, `sonicpad-routing-proxy`, `sonicpad-health` | same wait bound changed 60 → 300 |
| `revival/tools/phase3_assets/usr/lib/sonicpad/health_supervisor.py` | `moonraker_matcher` normalizes both expected and argv paths with `os.path.normpath(os.fsencode(...))` and still requires a `moonraker.py` token |
| `revival/tools/phase3f_rc4_postboot_hotfix.py` | approval-gated persistent slot-B deployment tool with backup manifest, apply/verify/status/rollback |
| `revival/tools/phase3f_rc4_slot_a_compat.py` + `phase3f_legacy_a_init/` | installs actual legacy-A delegates and slot-aware guards in the shared overlay |
| `revival/tools/phase3_swu.py` | recognizes `.25` / RC5 labeling |
| `revival/tools/phase3_build_rc5.py` | reproducible next-release build entry point |
| `revival/tools/test_phase3f_rc4_postboot_hotfix.py`, `test_phase3f_rc4_slot_a_compat.py` | regression coverage for wait gates, matcher normalization, freshness counting, hotfix apply/verify/rollback, legacy guard delegation and idempotence |

No release archive, seed checksum, user data, printer config or bootloader
environment was modified by the runtime hotfix. The hotfix lives in the
writable overlay (`/overlay/upper/...` on `rootfs_data`) and snapshots under
`/mnt/UDISK/sonicpad/hotfix/`.

## 4. Persistent repair and validation

### 4.1 Deployment

- Hotfix backup root: `/mnt/UDISK/sonicpad/hotfix/rc4-postboot-20261224T164829Z`
- Initial file hotfix: 12 files (8 klipper/Moonraker init scripts + builder,
  proxy, health init scripts + `health_supervisor.py`), all changed and
  verified. Manifest:
  [rc4-postboot-hotfix-manifest.json](../artifacts/phase3f/rc4-postboot-hotfix-manifest.json).
- Slot-A compatibility backup root:
  `/mnt/UDISK/sonicpad/hotfix/rc4-postboot-20261224T164829Z/slot-a-compat`;
  8 legacy delegates installed and 8 overlay scripts guarded, all verified.
  Manifest:
  [rc4-slot-a-compat-manifest.json](../artifacts/phase3f/rc4-slot-a-compat-manifest.json).
- Health supervisor restart (before reboot) immediately produced
  `healthy:true`, freshness all `1`, `verify_ok:true`.

### 4.2 Owner-approved clean reboots

1. First clean reboot after hotfix deployment: all four Moonraker ports
   returned and automatic startup succeeded; health `healthy:true`.
2. The shared-overlay slot-A guard was added after discovering legacy A has
   the same S55 symlinks. Syntax (`sh -n`) passed for all 11 init scripts;
   RC4 `enabled` checks for both wrapped init scripts returned rc 0.
3. Final owner-approved clean reboot:
   - ports dropped at 18:17:08 UTC; SSH/HTTP returned 18:17:21 UTC;
   - Moonraker 7126/7127/7128 up at 18:17:56 UTC and 7125 at 18:18:01 UTC;
   - all services auto-started; no manual service starts after this reboot;
   - verified 18:20:55 UTC: `rootfs=1.0.6.54.24-rc4`, `runtime=rc4`,
     `bootB/rootfsB`, `root=/dev/mmcblk0p8`, `swu_version=1.0.6.54.24`;
   - health: `healthy:true`, `failure_streak:0`, `verify_ok:true`,
     `trial:null`, freshness `{builder:1, klipper_slot_1:1,
     moonraker_slot_1..4:1, proxy:1}`.

All registry/delegation/hash checks passed after final reboot:

- 8/8 legacy delegates byte-exact at `/usr/lib/sonicpad/legacy-a-init/`;
- 8/8 guard counts valid; 11/11 init scripts pass `sh -n`;
- builder/proxy/health/health_supervisor core fixed hashes match;
- slot hashes:
  `bootA` `84eeb658…354d`, `rootfsA` `71341330…d9b6` (unchanged);
  `bootB` `6154e17f…9bf8`, `rootfsB` `6551891f…9e9d` (RC4).

No SWU, FEL, USB write or printer MCU flash was performed during this hotfix
task.

### 4.3 Known residual observations

- `health.json` retains a stale `last_error` string from early boot samples
  (Moonraker ports not yet reachable) even after recovery; final `healthy` is
  `true`, `failure_streak` is 0, and the error is not a current failure.
- Klipper slot 1 remains in `error` / `standby` because the printer MCU is
  absent/off as owner-confirmed; no active print, motion, heating or MCU
  flash was involved.
- Slot A was **not booted** for a live delegation test. Its raw partitions
  are unchanged, its exact backup-derived init scripts are installed, and
  the guard delegation was unit-tested in a disposable shell simulation.

## 5. RC5 next reproducible USB release

Build reproducer: `revival/tools/phase3_build_rc5.py` using the same inputs
and pipeline as RC4 plus the fixed source. Work root:
`<wsl>:/root/phase3f-rc5-build`; private copies/checksums:
`H:\Ai projects\SonicPad\artifacts\phase3c\private\rc5\`.

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| `rc5.sqsh` | 490,381,312 | `a6b2d9582f057e6ca215ab141f30286999ecf7238ec1ad405a32b65362afbc3c` |
| `release-rc5.tar.gz` | 103,280,748 | `34b0b168304f737ea5198a3added5ed5d4aa32d03f2ca7e1c7ad82beb9d9f4a4` |
| full `t800-sonic_lcd-ab_1.0.6.54.25.swu` | 502,370,816 | `598467b7f92b8937542ffed2ba1f16b4873eca0de340a529e685c2640166b641` |
| full `config.ini` | 195 | `55b8447759567d8c18b7b28fbf15acff87f5d9046cea8aab668542ed3f6213af` |
| minimal `t800-sonic_lcd-ab_1.0.6.54.25.swu` | 501,354,496 | `8c0315107eb15563267aa75edb31ec388fe206db21cf8ac39bc2d0d5b3c53425` |
| minimal `config.ini` | 195 | `b0268729b4c79e743f8fa014fa310117c7e22d3aad940a0ea1f50a1baae4b92e` |

`rc5.sqsh` SHA-256 `a6b2d958…bc3c`, full SWU MD5
`5c823e1de563b8882abfa5731d4233a9`, minimal SWU MD5
`6d278493dea8ec879a4d2a27a0228db9`; both full and minimal stock
`swupdate --check` returned `successfully checked`. All 9
`private/rc5/SHA256SUMS` entries verified OK. The RC5 rootfs contains 11/11
init scripts with exactly one 300-second gate and no 60-second gate; the
fixed health matcher matches the live hotfixed file; BootGuide has 18
generated files and 32 quarantine files. Before the overlay slot-A guards
were added, all 12 live hotfixed files matched RC5 rootfs hashes; after the
guards, the 4 core fixed files still match and the 8 guarded live scripts
carry the same wait fix plus the slot-A delegation guard. RC5 does not need
the overlay guard because its fixed init scripts are in the new rootfs
image.

Detailed manifest: [rc5-release-summary.json](../artifacts/phase3f/rc5-release-summary.json).

## 6. Tests and Git

- Phase 3 suite: **91 tests pass** (including 17 new hotfix/compat tests).
- Routing-proxy suite: **14 tests pass**.
- Plan commit: `75ed184` (pushed).
- Root-cause fix commit: `2cfe9d8` (pushed).
- Final validation/report commit: see `git log` / push receipt.

## 7. Scope note

RC5 was deliberately **not** flashed. The live device remains on RC4 slot B
with the validated persistent overlay hotfix; slot A remains the legacy
V1.11.04 fallback. Printer MCU was not flashed.
