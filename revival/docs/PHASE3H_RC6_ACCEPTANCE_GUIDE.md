# Phase 3H — RC6 installation and physical acceptance guide

> **RC7 erratum — do not use the slot-preservation or OTA acceptance claims
> below as written.** The stock A/B updater writes the inactive slot. A USB SWU
> started from RC4 on slot B therefore overwrites **slot A** and boots
> `rootfsA`; the "minimal-write" variant omits only the U-Boot write. It does
> not preserve slot A. The physical read-only RC6 audit on 2026-12-26 observed
> exactly this (`bootA`/`rootfsA`, slot B retaining RC4). RC7 adds transactional
> runtime activation and version-aware overlay migration and records slot
> effects as machine-checked manifest metadata. See
> [PHASE3I_RC7_RELEASE_REPORT.md](PHASE3I_RC7_RELEASE_REPORT.md).
>
> The RC6 audit also found persistent `/overlay/upper` copies shadowed RC6
> lower init scripts, leaving `current -> releases/rc4` and the OTA routing
> proxy unguarded. Those are RC6 findings, not a valid acceptance state. RC7
> corrects the architecture; RC6 evidence remains historical.

**Date:** 2026-12-25  
**Status:** offline final audit **PASS — GO for separately-approved physical
acceptance only**; not physically validated. **No physical installation,
burn, reboot or reset is authorized or performed by this guide.**

See the [final release audit](PHASE3H_RC6_FINAL_RELEASE_AUDIT.md) for the
GO/NO-GO rationale and [release report](PHASE3H_RC6_RELEASE_REPORT.md) for
build evidence. RC6 packages and checksums are in the private workspace
bundle `artifacts/phase3c/private/rc6/`.

> **Do not use the superseded pre-audit bundle.** Any files matching the old
> hashes (`rc6.sqsh` `9c8ee5c2…a08a1`, full SWU `5606ed1c…ecd64`, minimal SWU
> `700fd675…18bf`, IMG `ea61589f…2b38f`) lack several validated RC4/RC5
> hotfixes and are retained only for forensic comparison under
> `artifacts/phase3c/private/rc6-preaudit-9c8ee5c2/`.

## 1. Package choices and audited hashes

| Choice | Files to place together | Notes |
|---|---|---|
| Full USB SWU | `full/t800-sonic_lcd-ab_1.0.6.54.26.swu` + `full/config.ini` | Includes official 54.20 kernel and U-Boot boot package plus the audited RC6 rootfs. |
| Minimal-write USB SWU | `minimal/t800-sonic_lcd-ab_1.0.6.54.26.swu` + `minimal/config.ini` | Same audited RC6 rootfs/kernel; omits U-Boot write and preserves existing U-Boot. |
| Standalone recovery | `img/t800-sonic_lcd_uart0-1.0.6.54.26.img` | Official 43.51 IMAGEWTY v3 template with both boot/rootfs/env pairs and boot package replaced from the same audited RC6 build. |

Both SWU variants deliberately have the same `t800-…swu` filename. Do **not**
mix a SWU from one directory with the other directory's `config.ini`, and do
not leave both variants on the USB root at once. Keep an unmodified copy of
the chosen pair outside the USB root as backup evidence.

Audited SHA-256 values:

| Artifact | SHA-256 |
|---|---|
| `rc6.sqsh` | `9bdd6e72495671fd3de9ce1270681097ee039a47961d3844b78aeedf108aac0b` |
| Full SWU | `29982927fde801125b201b21dd97c6f78c038cd0d90ba1920fa0f112edd8940a` |
| Minimal-write SWU | `eb9743ea1fe34ab31ceff858279fca46fab478b6feca99b4efa04b794c797885` |
| Standalone IMG | `d8542c18ec0929a104d9fb5824301aab2e464b90e9430b56afaef65859aa35cd` |
| Full `config.ini` | `c6df8e8f9fb6c6ebdcc9c964771f5e817efeb6f4f3c92b85a309a6a6f19f91b4` |
| Minimal `config.ini` | `bfc6ecf495ccac918887cb9a749f918fc5ac14dee01fed279183b4f0bda603fa` |

Before copying, verify the private bundle:

```sh
cd artifacts/phase3c/private/rc6
sha256sum -c SHA256SUMS
```

All 11 entries must report `OK`. Key SHA-256 values and metadata are also in
the [release summary](../artifacts/phase3h/rc6-release-summary.json) and
[final audit](../artifacts/phase3h/rc6-final-release-audit.json).

## 2. Preconditions and explicit approval gate

No step in this document is authorized until the owner gives **one explicit
approval for the exact device and package path**. Approval from an earlier RC
or a general “continue RC6” instruction must not be reused for a physical
write. The approval must say whether it covers:

- the chosen install path: full SWU, minimal-write SWU, or standalone IMG;
- a reboot and/or a factory reset;
- any printer-MCU or motion/heating action (normally keep this out of scope
  for the RC6 installation acceptance until the other gates pass).

Before any physical write, on a device explicitly chosen and approved:

1. Confirm the target is the intended SonicPad T800 and hardware revision.
   Keep the verified backup set and unchanged slot-A legacy V1.11.04 fallback
   intact.
2. Confirm no print is active/paused and all configured Klipper instances and
   host health are in the expected state, or record any intentionally powered
   off/dormant printer as a documented conditional gate. Do not stop an
   active print or updater.
3. Confirm no active `swupdate`/updater process, no pending `swu_*` boot
   variables and no required update marker is present. The passive
   `/sbin/swupdate-progress -w` watcher is expected and must be left alone.
4. Recheck the artifact hash, the exact `config.ini` pair, the chosen variant
   and storage/eMMC health. Record timestamps, boot environment and health
   before touching anything.
5. Record the owner's approval text, target device identity and exact chosen
   files in the acceptance log before starting.

This guide does not authorize a write. The live SonicPad has remained on RC4
slot B; RC5 was never flashed; no RC6 physical install has occurred.

## 3. USB SWU installation (only after approval)

1. Prepare a FAT32 USB root containing **exactly** the selected audited SWU
   plus its matching `config.ini` from the same variant directory. Safely
   eject it.
2. Follow the backup, update-state safety and USB acceptance procedure in
   [PHASE3F_ACCEPTANCE_RECOVERY.md](PHASE3F_ACCEPTANCE_RECOVERY.md) and
   [STOCK_RECOVERY_GUIDE.md](STOCK_RECOVERY_GUIDE.md), using the RC6 pair
   above instead of older RC4/RC5 names.
3. On the UI, accept only the RC6 1.0.6.54.26 update prompt. While it runs,
   do not remove power or USB and do not start another print, reboot or
   updater.
4. After it finishes, verify the expected slot/env layout and release marker
   before declaring success. The full image may write kernel/U-Boot; the
   minimal variant intentionally omits the U-Boot image entry.
5. Do not flash the pre-audit bundle or a mixed pair. If the UI, checksum or
   boot state looks wrong, stop and use the documented recovery path rather
   than retrying a second flash.

Expected rootfs marker:

```text
rootfs=1.0.6.54.26-rc6
runtime=rc6
base=1.0.6.54.20
```

## 4. Standalone FEL/PhoenixSuit IMG (only after separate approval)

Use the audited private `img/t800-sonic_lcd_uart0-1.0.6.54.26.img` with the
Allwinner/PhoenixSuit workflow on a **separately approved** device. Follow the
hardware/FEL cautions and tool preparation in
[STOCK_RECOVERY_GUIDE.md](STOCK_RECOVERY_GUIDE.md); do not guess a port or
mass-storage target. Do not write the IMG to an ordinary filesystem USB/SD
card.

No tool invocation from this section was run on hardware. Offline checks
verified the IMAGEWTY v3 header, 41 segment entries, both A/B boot/rootfs/env
pairs, boot package, immutable 54.20/SonicPad system segments, all V
checksums, both env CRCs, 46,481,408 bytes of headroom in each 512 MiB
rootfs slot, and that both `rootfs.fex` slots are byte-hash-identical to the
audited SquashFS. Only a real approved FEL burn and recovery test can prove
tool/bootloader compatibility.

## 5. Physical acceptance checks

Record exact command output, file hashes and timestamps for each item after
an approved install. Do not claim an item from offline evidence alone.

### A. Boot, slot and preserved baseline

- The device boots to the original Creality UI (Fluidd-pad/Qt shell), with
  the original Klipper/Moonraker workflow and LED/screen behavior.
- `/etc/sonicpad-release` is `rootfs=1.0.6.54.26-rc6`,
  `runtime=rc6`, `base=1.0.6.54.20`.
- `fw_printenv` reports the intended `boot_partition`/`root_partition`,
  `swu_version` 1.0.6.54.26 when applicable, and no stuck pending `swu_*`.
- `sonicpad-runtime`/health reports healthy (`healthy:true`,
  `verify_ok:true`, no unexpected failure streak).
- Slot A remains the preserved legacy V1.11.04 fallback; no unintended slot
  or U-Boot write occurred on the minimal-write variant.

### B. Validated RC4/RC5 hotfixes (explicit audit gate)

Re-check the installed rootfs and running services for all of these:

- `/usr/lib/sonicpad/phase3f_qt_bridge_compat.py` is present with SHA-256
  `1538e6a1a90d4279de93c2b4b818304bb7d05b2cfc5ab22ff961bcc36b34c69d`.
- `/usr/lib/sonicpad/mcu_builder.service_compat.py` is present with SHA-256
  `10acd466ed7cae0aef278f4374730a3b3ef1d1dae68474da775d147871bb704f`, and the
  running builder command uses that wrapper while retaining the exact
  `mcu_builder.service` token.
- `/etc/init.d/sonicpad-builder` has SHA-256
  `480068e6e912dd2070e892632003cfe603ca5a6fcb085fdd76164e2082294823` and
  launches `/usr/lib/sonicpad/mcu_builder.service_compat.py`.
- `/usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js` is 101,872 bytes with
  SHA-256 `5ccfcdd5af3ce6555236df102ebd519879441319d5a98d018b198880b2208016`;
  the served chunk matches. Source/build tests cover the failure-status,
  poll-timeout and immediate-POST-error branches. Do not deliberately break
  the builder to force a failure path on hardware.
- Original **Other Settings → Printer Firmware Tools → Generate → Export**
  still works on an idle printer without flashing the MCU. Confirm the
  generated config is the modern v0.14 one with the selected bootloader,
  clock and interface; record build ID/manifest and exported file hash.
- `/usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py` is present with SHA-256
  `b73ca7c0d702f461b7c73cbd56a222c13de45053d4ff5ab80524cf260982e1d8`;
  `/usr/lib/sonicpad/runtime_boot.sh` has SHA-256
  `bd5bfd6929ddeadec22f4533c302ade5afc51098ccfd5ac95184fb726c48b35e` and its
  reconciler hook runs before Klipper/Moonraker.
- The common default template
  `usr/share/klipper-brain/printer_config/config/cx_printer.cfg` is 55 bytes,
  SHA-256 `7814e00eac6cd4e03993a0503cff79d5b3bb5073b0dc149877b6633f84440d1d`,
  with `path: /mnt/UDISK/.crealityprint/upload`. After boot, all four slot
  configs have that canonical path; `/root/gcode_files` points to it;
  Moonraker roots report the same upload root and no path-mismatch warning.
  Upload a distinct harmless test file through each slot’s Moonraker port
  (ports 7125–7128), verify matching SHA-256 and visibility from all slots,
  and confirm Klipper can select it without starting a print or motion.
- All 11 runtime init scripts contain the 300-second gate and no 60-second
  gate; the normalized Moonraker health matcher is present.
- BootGuide has 18 generated v0.14 assets and 2 directory assets matching
  `/usr/share/klipper-brain/bootguide-manifest.json`, plus 32 quarantined
  legacy files. Do not run motion/heating tests while an MCU link is absent.

### C. OTA isolation (source/build evidence already present; physical replay
still required)

- `/etc/init.d/sonicpad-routing-proxy` passes `--ota-isolation` to the
  running routing proxy.
- `/etc/sonicpad-ota-isolation.json` exists with schema
  `sonicpad-ota-isolation/1` and `enabled: true`.
- `/etc/hosts` contains one `0.0.0.0 upgrade-pkg-yjy.creality.com` line.
- Each of the three ThingsBoard modules has three
  `8005/settings/system_upgrade` markers and no `8003`/`8004` marker for that
  path.
- From a local HTTP client on the approved device:
  - `GET /settings/system_upgrade/?method=get_system_upgrade_info` returns
    `code: "0000"`, `current_version == version == 0`, empty `download_url`
    and no update dialog.
  - POSTing `start_system_upgrade`, `start_system_install`,
    `download_system_upgrade_file` or `get_upgrade_list` to
    `/settings/system_upgrade/` returns code `"1006"` and does not start an
    updater.
  - `/settings/firmware/upgrade/` returns code `"1006"`.
  - Read-only/manual-USB helper calls (for example `udisk_upgrade_file`) are
    not blocked by the guard; do not invoke a real install just to test it.
- Recheck all of the above **after reboot** and again **after an approved
  factory reset**, confirming the original UI and manual USB/factory-reset
  paths still work. Factory reset must not leave OTA enabled.

### D. Manual USB and recovery paths

- After approval, verify the vendor manual USB flow still detects a known
  audited RC6 SWU and matching `config.ini`, and that
  `S99swupdate_autorun`/`swupdate_cmd*.sh` are intact. Do not interrupt an
  install to manufacture a failure.
- Verify failure/rollback only under an explicitly approved test plan: slot A
  legacy backup, the audited RC6 IMG via FEL/PhoenixSuit, and recovery after
  an aborted install remain the intended recovery layers.
- Confirm no owner data/credentials were introduced into the distributable
  rootfs. The committed leakage scan reports zero unresolved hits, five known
  benign stock PEM-format hits and 45 files over 4 MiB skipped; recheck from
  the installed rootfs as appropriate.

### E. GO/NO-GO to proceed past this gate

- **GO** to the next physical step only when the approved variant installs
  cleanly, all applicable §5.A–D checks pass after an approved reboot (and
  after an approved factory reset if that was in scope), hashes match, and no
  unexpected device or printer activity occurs.
- **NO-GO** if any hash/format check fails, the device does not boot to the
  original UI, health is not healthy, any hotfix file/hash/path or OTA guard
  is missing or wrong, a manual/USB/factory path is lost, or the printer/MCU
  behaves unexpectedly. Stop and recover; do not retry a second flash or MCU
  action without new evidence and explicit approval.

## 6. Rollback / stop conditions

- Preserve the verified backup and slot-A legacy V1.11.04; never overwrite or
  erase it during an RC6 test.
- Stop and recover if an install reports a hash/format error, the device
  fails to reach the original UI, health does not become healthy, the OTA
  guard is absent, or a printer/MCU is unexpectedly busy.
- Do not interrupt power/USB during an approved install. Do not perform a
  second SWU install, FEL burn, factory reset or MCU flash to “retry” without
  new evidence and explicit owner approval.
