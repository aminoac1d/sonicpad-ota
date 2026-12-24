# Phase 3F — RC4 post-boot hotfix plan

**Date:** 2026-12-24  
**Branch:** `phase2d/native-builder-corrections`  
**Scope:** targeted fixes for two defects observed on the first physical RC4
A-to-B boot. No slot A write, no printer MCU flash and no further SWU flash is
planned unless the hotfix proves technically insufficient.

## 1. Observed defects

The direct full RC4 update completed and booted `bootB`/`rootfsB` with
`swu_version=1.0.6.54.24`. Slot A remained byte-identical to the Phase 1
legacy backup. Post-boot verification found two runtime defects:

1. **Partial automatic service startup after first RC4 boot.**
   - Only Moonraker slots 3 and 4 auto-registered with procd.
   - Moonraker slots 1 and 2, Klipper slot 1, `sonicpad-builder`,
     `sonicpad-routing-proxy` and `sonicpad-health` had empty procd service
     registrations.
   - Starting the missing services manually succeeded and all listeners
     remained stable.
   - Timing: `/tmp/booting_state` was written at 16:24:04 +0100 and
     `runtime-ready` at 16:24:48 +0100; Moonraker slots 3/4 logged at
     16:25:01 +0100. The service init scripts poll `runtime-ready` for only
     60 seconds, so first-boot runtime bootstrap can outlast their wait and
     those services return without calling `procd_open_instance`. procd does
     not retry a start that returned without an instance.
   - This is a startup ordering/timeout bug, not missing config or corrupt
     runtime data.

2. **Health supervisor false-negative on Moonraker config paths.**
   - With all four Moonraker ports reachable and `verify.ok=true`,
     `health.json` reported `healthy:false`, freshness `0` for all four
     Moonraker slots, and errors `no fresh active-release process for
     moonraker_slot_N`.
   - Init scripts pass `-c /mnt/UDISK//printer_config[m]/moonraker.conf`
     (double slash from `USERDATA=/mnt/UDISK/`).
   - `printer_state.slot_info()` canonicalizes the expected path to
     `/mnt/UDISK/printer_config[m]/moonraker.conf` (single slash).
   - `health_supervisor.moonraker_matcher()` performs an exact byte-membership
     test on argv, so it never matches a live Moonraker process. Klipper uses
     its UDS and matches; builder/proxy match their module names.
   - `trial=null`, so no rollback was attempted. This is still a real
     availability/acceptance defect.

## 2. Root-cause fixes

### 2.1 Startup wait

- Centralize the wait bound in `phase3_rootfs.patch_one_init()` as
  `RUNTIME_WAIT_SECONDS = 300` (was hard-coded 60).
- Update the three asset init scripts that contain the same wait:
  `sonicpad-builder`, `sonicpad-routing-proxy`, `sonicpad-health`.
- The wait remains bounded and still requires the real `runtime-ready`
  marker; it does not bypass runtime verification or start services early.
- The 300-second bound exceeds the observed ~84-second first boot while
  remaining finite if runtime bootstrap genuinely fails.

### 2.2 Health path matching

- Normalize both the expected Moonraker config path and each argv token with
  `os.path.normpath()` (bytes form via `os.fsencode()`), then require a
  `moonraker.py` argv token in addition to the normalized config match.
- Preserve the existing strict identity check (`process_uses_release`) and
  all other matchers. The change accepts `//` and other harmless path
  spelling differences but never matches a different config path.

### 2.3 Regression tests

Add `revival/tools/test_phase3f_rc4_postboot_hotfix.py` covering:

- generated klipper/Moonraker init scripts wait at least 300 seconds and
  retain the `runtime-ready` gate;
- all asset init scripts use the same wait bound;
- Moonraker matcher accepts single-slash, double-slash and normalized paths
  for the correct config, and rejects other paths or non-Moonraker argv;
- freshness counting matches a live-style argv with double slashes;
- the live hotfix transformer is idempotent, refuses unexpected input and
  produces the same intended source changes;
- hotfix rollback/status helpers preserve file modes and content.

Run the existing Phase 3 and routing-proxy test suites in addition to the new
test.

## 3. Persistent slot-B runtime repair (no SWU flash)

Add `revival/tools/phase3f_rc4_postboot_hotfix.py` as a reproducible,
approval-gated deployment helper:

1. Verify current slot is B / `rootfs=1.0.6.54.24-rc4`, release `/mnt/UDISK/sonicpad/current -> releases/rc4`, and `swu_version=1.0.6.54.24`.
2. Snapshot every file to be changed under
   `/mnt/UDISK/sonicpad/hotfix/rc4-postboot-<UTC>/files/` plus a manifest
   with original and patched SHA-256 values and modes.
3. Persist the fixes in slot B's writable overlay upper layer:
   - all 11 init scripts with the `runtime-ready` wait (builder, proxy,
     health, four klipper services, four Moonraker services): `60 -> 300`;
   - `/usr/lib/sonicpad/health_supervisor.py`: normalized Moonraker matcher.
   These become `/overlay/upper/...` files (on `rootfs_data`) so they survive
   reboot without rewriting rootfsB or touching slot A's raw partitions.
4. Reload the health supervisor immediately and require `healthy:true` with
   all four Moonraker freshness counts non-zero and `verify.ok=true`.
5. The helper supports `--status`, `--verify`, and rollback from the saved
   snapshot. The release archive, seed checksum, `/mnt/UDISK` user data and
   printer configs are untouched.

The live hotfix is only deployed after the approval gate below. Slot A is
never written; `/mnt/UDISK` user files are not deleted or rewritten by the
hotfix; no printer MCU command is issued.

## 4. Validation and approval gate

1. Apply the hotfix; restart only the health supervisor; confirm immediate
   `healthy:true` with four Moonraker instances, builder and proxy healthy.
2. Before any reboot, ask the owner explicitly for reboot approval.
3. After approval, perform one clean reboot (no SWU, no FEL, no USB write)
   and verify:
   - `boot_partition=bootB`, `root_partition=rootfsB`,
     `swu_version=1.0.6.54.24`; `/etc/sonicpad-release` is RC4;
   - **all** expected services auto-register without manual starts:
     Moonraker 7125–7128, Klipper slot 1, builder 8070, proxy 8005,
     health supervisor;
   - `health.json` is `healthy:true`, `verify.ok=true`, freshness non-zero for
     all four Moonraker slots, builder, proxy and configured Klipper slot;
     `trial=null` (no rollback triggered);
   - hotfix files still match their patched hashes after reboot;
   - slot A `bootA`/`rootfsA` hashes remain the Phase 1 legacy values;
   - no MCU flash or G-code/motion/heating was performed.
4. If reboot validation fails, use the saved snapshot to roll back the
   overlay files, restart/revalidate, and report NO-GO; do not flash printer
   MCU and do not modify slot A.

## 5. Next reproducible USB release

Build the next release candidate from the fixed source, **RC5 /
`1.0.6.54.25`** (`rootfs=1.0.6.54.25-rc5`):

- add `.25` RC5 labeling to `phase3_swu.py` and a small reproducible
  `phase3_build_rc5.py` entry point using the existing generic build flow;
- build a fresh release archive, SquashFS, full and minimal SWU/config pairs
  with the fixed init scripts and health supervisor;
- run stock `swupdate --check`, CRC/CPIO checks, manifest/asset/hash checks
  and the offline tests again;
- retain full SWU as the default installation artifact; minimal stays
  conditional;
- **do not flash the new SWU** in this task. RC5 proves the permanent fixes
  are reproduced in the next USB release; the persistent slot-B repair is
  validated separately on hardware.

## 6. Deliverables

- source fixes and regression tests in GitHub;
- pushed plan and final hotfix report;
- slot-B persistent runtime repair validated after owner-approved clean
  reboot;
- private RC5 reproducible release artifacts with hashes/evidence (outside
  Git, binary artifacts not pushed);
- final report with slot A hashes, update/boot health evidence and any
  residual limitations.

## 7. Implementation addendum — shared overlay and slot-A preservation

During implementation it was confirmed that `/overlay/upper` (ext4 on
`rootfs_data`) is mounted by both A/B slots by the legacy `mount_root` logic.
Legacy slot A has its own `/etc/rc.d/S55klipper_service*` and
`S55moonraker_service*` symlinks, so patching only `/etc/init.d/...` in the
shared overlay would have shadowed slot A's original init scripts with RC4
versions. That would not satisfy the requirement to preserve slot A even
though the raw p5/p7 partitions stayed unchanged.

To close this without another SWU flash or a bootloader change:

1. The Phase 1 encrypted `mmcblk0p7` backup was decrypted locally and its
   raw SHA-256 matched the preserved `rootfsA` hash
   `71341330b45102908ab219228a6e60eced9b21dcba163336f642ecc98af3d9b6`.
2. The eight actual legacy Klipper/Moonraker init scripts were extracted
   from that verified backup and committed byte-exact under
   `revival/tools/phase3f_legacy_a_init/` (hashes in
   `phase3f_rc4_slot_a_compat.py`).
3. `phase3f_rc4_slot_a_compat.py` installs them to
   `/usr/lib/sonicpad/legacy-a-init/` and prefixes the eight overlay
   `/etc/init.d` scripts with:
   `if [ ! -f /etc/sonicpad-release ]; then exec /usr/lib/sonicpad/legacy-a-init/<name> ...; fi`.
   Slot B has `/etc/sonicpad-release` and keeps the RC4 hotfixed scripts;
   legacy slot A does not have that file and delegates to its originals.
4. The legacy scripts are wrapped in a backup snapshot under the same hotfix
   root (`.../slot-a-compat`); guards and exact legacy hashes are verified
   after reboot.

Regression tests in `test_phase3f_rc4_slot_a_compat.py` cover the exact
legacy hashes, guard idempotence/validation, apply/verify/rollback and a
disposable shell delegation simulation for both missing/present release
markers. The final clean reboot was approved by the owner after this
compatibility guard was installed.

RC5 does not require this overlay guard because its fixed RC4 init scripts
are built directly into the new `rootfsB` image; slot A is a separate
partition. RC5 was built before the guard was added, and its rootfs matches
the 12 pre-guard hotfix files byte-for-byte. The live slot-B overlay has the
guard only to make the no-SWU hotfix safe for the shared overlay.
