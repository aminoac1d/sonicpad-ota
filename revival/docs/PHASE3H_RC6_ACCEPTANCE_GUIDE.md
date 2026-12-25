# Phase 3H — RC6 installation and physical acceptance guide

**Date:** 2026-12-25  
**Status:** offline candidate only; **no physical installation is authorized
or performed by this guide**

RC6 packages and checksums are in the private workspace bundle
`artifacts/phase3c/private/rc6/`. See the
[RC6 release report](PHASE3H_RC6_RELEASE_REPORT.md) for build/validation
evidence.

## 1. Package choices

| Choice | Files to place together | Notes |
|---|---|---|
| Full USB SWU | `full/t800-sonic_lcd-ab_1.0.6.54.26.swu` + `full/config.ini` | Includes official 54.20 kernel and U-Boot boot package plus RC6 rootfs. |
| Minimal-write USB SWU | `minimal/t800-sonic_lcd-ab_1.0.6.54.26.swu` + `minimal/config.ini` | Same RC6 rootfs/kernel; omits U-Boot write and preserves existing U-Boot. |
| Standalone recovery | `img/t800-sonic_lcd_uart0-1.0.6.54.26.img` | Official 43.51 IMAGEWTY v3 template with both boot/rootfs/env pairs and boot package replaced from the same RC6 build. |

Both SWU variants deliberately have the same `t800-…swu` filename. Do **not**
mix a SWU from one directory with the other directory's `config.ini`, and do
not leave both variants on the USB root at once. Keep an unmodified copy of
the chosen pair outside the USB root as backup evidence.

Verify the private bundle before copying:

```sh
cd artifacts/phase3c/private/rc6
sha256sum -c SHA256SUMS
```

Key SHA-256 values are in the [release summary](../artifacts/phase3h/rc6-release-summary.json).
For example, the full SWU is
`5606ed1c5f8e1b4562361e1c8893bd639ec9b17a79c4120754605d7407fecd64` and the
standalone IMG is
`ea61589f67b904e65b45bd930386e10096ba9b7df7913313e9cf60e9b6a2b38f`.

## 2. Preconditions and approval gate

Before any write, on a device explicitly chosen and approved by the owner:

1. Confirm the target is the intended SonicPad T800 and the intended hardware
   revision. Keep the verified backup set and unchanged slot-A legacy
   V1.11.04 fallback intact.
2. Confirm no print is active/paused and all configured Klipper instances and
   host health are in the expected state, or record any intentionally powered
   off/dormant printer as a documented conditional gate. Do not stop an
   active print or updater.
3. Confirm no active `swupdate`/updater process, no pending `swu_*` boot
   variables and no required update marker is present. The passive
   `/sbin/swupdate-progress -w` watcher is expected and must be left alone.
4. Recheck the artifact hash and the exact config.ini pair. Check storage
   headroom and eMMC health.
5. Obtain **one explicit owner approval for the exact device and package
   path** before starting a USB install, FEL/PhoenixSuit burn, reboot,
   factory reset or printer MCU action.

This RC6 guide does not authorize a write. The live SonicPad has remained on
RC4 slot B; RC5 was never flashed; no RC6 physical install has occurred.

## 3. USB SWU installation (only after approval)

1. Prepare a FAT32 USB root containing exactly the selected SWU plus its
   matching `config.ini` from the same variant directory. Safely eject it.
2. Follow the existing backup, update-state safety and USB acceptance
   procedure in [PHASE3F_ACCEPTANCE_RECOVERY.md](PHASE3F_ACCEPTANCE_RECOVERY.md)
   and [STOCK_RECOVERY_GUIDE.md](STOCK_RECOVERY_GUIDE.md), using the RC6 pair
   above instead of the older RC4/RC5 filenames.
3. On the UI, accept only the RC6 1.0.6.54.26 update prompt. While it runs,
   do not remove power or USB and do not start another print, reboot or
   updater.
4. After it finishes, verify the expected slot/env layout and release marker
   before declaring success. The full image may write kernel/U-Boot; the
   minimal variant intentionally omits the U-Boot image entry.
5. If the UI, checksum or boot state looks wrong, stop and use the documented
   recovery path rather than retrying a second flash.

The exact swu version marker expected in the rootfs is:

```text
rootfs=1.0.6.54.26-rc6
runtime=rc6
base=1.0.6.54.20
```

## 4. Standalone FEL/PhoenixSuit IMG (only after separate approval)

Use the private `img/t800-sonic_lcd_uart0-1.0.6.54.26.img` with the
Allwinner/PhoenixSuit workflow on a **separately approved** device. Follow the
hardware/FEL cautions and tool preparation in
[STOCK_RECOVERY_GUIDE.md](STOCK_RECOVERY_GUIDE.md); do not guess a port or
mass-storage target. Do not write the IMG to an ordinary filesystem USB/SD
card.

No tool invocation from this section was run on hardware. Offline checks
verified the IMAGEWTY v3 header, 41 segment entries, both A/B boot/rootfs/env
pairs, boot package, immutable 54.20/SonicPad system segments, all V
checksums, both env CRCs and 512 MiB partition fit. Only a real approved FEL
burn and recovery test can prove tool/bootloader compatibility.

## 5. Acceptance checks

Record exact command output and timestamps for each item after an approved
install. Do not claim an item from offline evidence alone.

### A. Boot and preserved baseline

- The device boots to the original Creality UI (Fluidd-pad/Qt shell), with
  the original Klipper/Moonraker workflow and LED/screen behavior.
- `/etc/sonicpad-release` is `rootfs=1.0.6.54.26-rc6`,
  `runtime=rc6`, `base=1.0.6.54.20`.
- `fw_printenv` reports the intended `boot_partition`/`root_partition`,
  `swu_version` 1.0.6.54.26 when applicable, and no stuck pending `swu_*`.
- `sonicpad-runtime`/health reports healthy; all 11 runtime-ready 300-second
  gates and the normalized Moonraker path matcher remain in the rootfs.
- BootGuide Generate/Export works on an idle printer without flashing the
  MCU; the 18 generated v0.14 assets and 32 quarantined legacy files are
  present.
- Multi-instance operation, all-slot canonical virtual-SD-card paths and
  normal printing setup are unchanged. Do not start a motion/heat test while
  an MCU link is absent.

### B. OTA isolation (source/build evidence already present; physical replay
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

### C. Manual USB and recovery

- After approval, use a disposable/known RC6 test path to verify the vendor
  manual USB flow still detects the SWU and matching `config.ini` and that
  `S99swupdate_autorun`/`swupdate_cmd*.sh` are intact. Do not interrupt an
  install to manufacture a failure.
- Verify a failure/rollback path only under an explicitly approved test plan:
  slot A legacy backup, the RC6 IMG via FEL/PhoenixSuit, and recovery after
  an aborted install remain the intended recovery layers.
- Confirm no owner data/credentials were introduced into the distributable
  rootfs. The committed leakage scan reports zero unresolved hits and five
  known stock PEM-string hits; recheck from the extracted installed rootfs.

## 6. Rollback / stop conditions

- Preserve the verified backup and slot-A legacy V1.11.04; never overwrite or
  erase it during an RC6 test.
- Stop and recover if an install reports a hash/format error, the device
  fails to reach the original UI, health does not become healthy, the OTA
  guard is absent, or a printer/MCU is unexpectedly busy.
- Do not perform a second SWU install or MCU flash to “retry” without new
  evidence and explicit approval.
