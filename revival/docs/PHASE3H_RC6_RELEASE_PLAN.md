# Phase 3H — RC6 consolidated release plan (USB SWU, PhoenixSuit IMG, OTA isolation)

> **RC7 erratum:** the stock A/B updater overwrites the inactive slot. From
> RC4 on slot B, both full and minimal RC6 SWUs overwrite slot A and boot it;
> minimal-write preserves U-Boot only. The IMG overwrites both slots. RC6
> statements promising legacy slot-A preservation across a B→A update were
> incorrect. See [PHASE3I_RC7_RELEASE_REPORT.md](PHASE3I_RC7_RELEASE_REPORT.md).

**Date:** 2026-12-25
**Branch:** `phase2d/native-builder-corrections`
**Status:** implemented, offline-built, rebuilt after the final package audit
and validated on 2026-12-25; **GO for separately-approved physical acceptance
only**. **Not physically flashed**; no device write is authorized by this
document

Implementation/build evidence: [RC6 release report](PHASE3H_RC6_RELEASE_REPORT.md) ·
[RC6 acceptance guide](PHASE3H_RC6_ACCEPTANCE_GUIDE.md) ·
[final release audit and GO/NO-GO](PHASE3H_RC6_FINAL_RELEASE_AUDIT.md) ·
[offline release summary](../artifacts/phase3h/rc6-release-summary.json) ·
[recovery checkpoint](PHASE3H_RC6_RECOVERY_CHECKPOINT.md)

## 0. Recovered starting point

The prior main session (`session-f656d675…`) ended with the provider's
`Prompt text cannot contain a NUL (U+0000) character` error after a tool printed
binary curl output. The work itself had reached a stable point:

- Ender-3 S1 Plus MCU acceptance was physically completed: the exported
  `v0.14.0+c9559fa-20261224_215947-spad-d399` image (36,444 B, SHA-256
  `10c98222…cda47`) was applied only after the card was rebuilt as MBR,
  8 GiB FAT32/4096 with the short `F10c98222.bin` name and inserted into the
  mainboard microSD slot. Homing, controlled heat tests and a small first-layer
  square completed. The owner accepted the physical functional milestone and
  asked to stop further print tuning and to move to RC6.
- After the test the printer USB device disappeared (owner-side power state);
  Klipper logged `Lost communication with MCU 'mcu'` and is in `shutdown` with
  the print `complete`. Health remained `healthy:true`. No further motion,
  heating or printing was attempted.
- The live SonicPad still runs RC4 on slot B with the persistent overlay
  hotfixes. Slot A is the preserved legacy V1.11.04 fallback. RC5 exists only
  as an offline candidate and was never flashed.
- Untracked evidence from the next MCU flash attempt and the SD-card
  verification was recovered and committed as `a96d5ed`.
- GitHub was one commit ahead of local (`506884a`, owner roadmap); local was
  fast-forwarded without rewriting any work.
- The two subagents started for OTA/IMG research (`ota-audit`,
  `phoenix-research`) both died on the NUL error before returning a final
  report. Their partial findings are folded into §§3–4 below.

Everything from RC4/RC5 that was already validated is retained. This phase does
not restart completed work: it consolidates it into RC6 and adds the two new
deliverables and OTA isolation.

The first RC6 build was rejected by the final package audit because it omitted
the physical Qt bridge adapter/wrapper and builder command, the patched
frontend failure handling, and the virtual_sdcard reconciler/hook/template.
`phase3h_rc6_hotfixes.py` now embeds those validated hotfix bytes at build
time, pins the resulting hashes to the physical-device values, and
`phase3h_rc6_audit.py` verifies them in the extracted rootfs and every
installation package. See [the final audit](PHASE3H_RC6_FINAL_RELEASE_AUDIT.md);
the pre-audit artifacts are preserved separately and must not be flashed.

## 1. Objective and deliverables

Deliver two independent packages from the same RC6 rootfs:

1. **USB SWU** — `t800-sonic_lcd-ab_1.0.6.54.26.swu` with the matching
   `config.ini` (plus the existing optional minimal-write variant).
2. **Standalone PhoenixSuit IMG** —
   `t800-sonic_lcd_uart0-1.0.6.54.26.img`, directly installable from a PC /
   FEL and usable for emergency recovery.

Both must install the same complete RC6 system, preserve the original
Creality UI and supported functionality, carry no owner-specific data or
credentials, and keep manual USB updates and FEL recovery working. Checksums,
installation/acceptance guides, reproducible scripts and evidence are part of
the deliverable.

**Not authorized here:** flashing the working SonicPad or printer MCU, any
physical FEL/PhoenixSuit burn, further print tuning, or a public firmware
release.

## 2. RC6 content (consolidated, not re-implemented)

| Included | Source / status |
|---|---|
| Official 1.0.6.54.20 base + pinned runtime `rc6` | existing `phase3_build_rc4.py` flow, `runtime-bundle-c3.tar.gz` unchanged |
| 300 s `runtime-ready` gate + health path matcher | RC5 source (`phase3_rootfs.py`, health asset) |
| BootGuide generated v0.14 assets (18 files) + legacy quarantine (32) | RC4, unchanged inputs (`/root/phase3f-build/bootguide-stage`) |
| Legacy Qt → Klipper v0.14 config adapter, frontend failure handling, builder wrapper | RC4 hotfix, unchanged |
| All-slot `virtual_sdcard` canonical path + boot reconciler | RC5 source (`phase3g_virtual_sdcard_fix.py`), unchanged |
| **OTA isolation** | new in RC6 (§3) |
| **Standalone PhoenixSuit IMG builder** | new in RC6 (§4) |

No new feature work from `FUTURE_ROADMAP.md` is started.

## 3. OTA isolation policy

### 3.1 Audited vendor surfaces (from the RC5 rootfs)

- `/etc/init.d/S99swupdate_autorun` → `/sbin/swupdate_cmd.sh` and
  `/sbin/swupdate_cmd_ab.sh` process SWU images, including the manual USB path.
  These are not removed: manual USB updates rely on them.
- `/usr/share/klipper-brain/CrealityPrint/settings/models.cpython-37.so`
  contains `SystemUpgradeModule` / `FirmWareUpdateModule`:
  `get_system_upgrade_info` (online check), `start_system_upgrade` (download),
  `start_system_install` (install), `get_firmware_upgrade_info`,
  `download_firmware_upgrade_file`, printer-upgrade helpers, as well as
  **manual USB** `udisk_upgrade_file` and **factory reset** `restore_factory`.
  Endpoints: `/settings/system_upgrade/`, `/settings/firmware/upgrade/`,
  `/api/server_upgrade/*`, `/upgrade/firmware/version/`.
- Original frontend `app.45351586.js`: startup `checkNet()` → `fnToUpgrade()` →
  GET `/settings/system_upgrade/?method=get_system_upgrade_info`; the update
  dialog then calls `start_system_upgrade`, `start_system_install`,
  `cancel_upgrade`, `clear_upgrade`. Manual USB uses `udisk_upgrade_file`
  (and `udisk_ignore_upgrade`); factory reset POSTs `restore_factory`.
- `printer/master_cxthingsboard.cpython-37.so`, `printer/multi_cxthingsboard…`
  and `printer/cxthingsboard…` hard-code
  `http://127.0.0.1:8004/settings/system_upgrade/…` (or `:8003` for the
  multi-instance modules). A cloud/ThingsBoard message can therefore reach the
  online OTA functions **directly**, bypassing nginx.
- `UPGRADE_DOMAIN` in `/mnt/UDISK/.crealityprint/url_env.yaml` is
  `https://c-smart.cxswyjy.com`; the static
  `/usr/share/script/system_upgrade_command.yaml` carries an upgrade package
  URL on `upgrade-pkg-yjy.creality.com` and **already** has
  `upgrade_command: false`. `/mnt/UDISK/.crealityprint/upgrade` exists and was
  empty on the live device.
- `S99swupdate_autorun`/`swupdate_cmd.sh` remain untouched. A boot only runs
  `swupdate` when `swu_mode` is set by a legitimate update flow.

### 3.2 Policy (defense in depth, not DNS-only)

1. **Routing proxy 8005 guard** (`mcu_builder/routing_proxy.py`, enabled by
   `--ota-isolation`):
   - `GET /settings/system_upgrade/?method=get_system_upgrade_info` returns a
     synthetic **success-shaped "no update"** payload (`current_version` ==
     `version` == 0, empty `download_url`, debug flag false). The vendor UI's
     automatic check therefore finds nothing to offer and shows no dialog.
   - All other `/settings/system_upgrade/` methods are denied with code
     `1006` **except** the manual-USB / factory-reset / cancellation allowlist:
     `udisk_upgrade_file`, `udisk_ignore_upgrade`, `udisk_update_faq`,
     `udisk_update_faq_cancel`, `udisk_update_faq_complete`,
     `udisk_display_upgrade`, `restore_factory`, `cancel_upgrade`,
     `clear_upgrade`, `get_system_upgrade_progess`.
   - `/settings/firmware/upgrade/` is denied entirely (the original UI never
     calls it; it is an online firmware-upgrade API).
   - Guard is off by default for older lab tests and enabled by the RC6
     service arguments only.
2. **Cloud-trigger path closed**: during rootfs assembly the three
   ThingsBoard `.so` modules are patched *in place*, same-length, so their
   hard-coded `127.0.0.1:8004|8003/settings/system_upgrade` strings point to
   the enforcing `127.0.0.1:8005` proxy. The patch count is asserted; other
   localhost vendor URLs stay unchanged so unrelated cloud features work.
3. **Network sink only as a secondary layer**: `/etc/hosts` in the rootfs maps
   the dedicated upgrade package host `upgrade-pkg-yjy.creality.com` to
   `0.0.0.0`. General Creality Cloud / MQTT domains are **not** blocked, to
   preserve unrelated vendor functionality. The policy does not depend on
   this DNS entry.
4. **State marker and build assertion**:
   `/etc/sonicpad-ota-isolation.json` records the policy id, blocked and
   allowed method lists; the rootfs manifest records the applied patches.
5. **Persistence**: every change lives in the read-only SquashFS rootfs
   (`/etc`, `/usr/share`, the release seed and init script), not in
   `/overlay` or `/mnt/UDISK`. The vendor factory reset (`recovery.sh` plus
   `restore_factory`) deletes `/overlay/*` and `/mnt/UDISK/*` only, so the
   isolation and the service arguments come back unchanged after reboot and
   after a factory reset. No runtime-only state is trusted.
6. **Preserved on purpose**: manual USB SWU (`udisk_upgrade_file` and
   `S99swupdate_autorun`/`swupdate_cmd*`), vendor `restore_factory`,
   FEL/PhoenixSuit recovery, Klipper/Moonraker, BootGuide Generate/Export,
   general Creality Cloud features, and existing user data layout.

## 4. Standalone PhoenixSuit IMG

### 4.1 Verified format facts

The official recovery
`t800-sonic_lcd_uart0-1.0.6.43.51.img` (921,485,312 B, SHA-256
`d9247da6…4cef7`) is an Allwinner **IMAGEWTY v3** container:

- main header `header_version=0x300`, `header_size=96`,
  `file_header_length=1024`, `num_files=41`,
  `total_image_size=921,485,312`, data begins at `0xA800` (43,008);
- each 1024-byte entry at `0x400 + i*0x400` has
  `maintype[8]`, `subtype[16]`, `filename[256]`, stored/original lengths at
  offsets 0x124/0x12c and a 32-bit absolute data offset at 0x134;
- each stored payload length is 16-byte aligned with zero padding; the next
  file starts at the next **1024-byte** boundary, with `0xCD` filling the
  inter-file gaps; EOF is padded with `0xCD` to a 4 KiB multiple (verified
  against all 41 entries and all 22 inter-file gaps of the official template);
- every `V… .fex` entry is the 4-byte little-endian **sum of 32-bit LE words**
  of the preceding payload; verified for all eight V entries;
- the two `boot.fex` (10,969,088 B), two `rootfs.fex` (446,038,016 B), two
  `env.fex` (131,072 B) and one `boot_package.fex` (1,015,808 B) are the A/B
  payload pairs; boot0, boot-resource, partition table and tools are separate.
- `env.fex` is U-Boot env: first 4 bytes CRC32 (LE) over bytes `[5:]`, byte 4
  = `0x01`, then NUL-separated `key=value` text. The template carries
  `swu_version=1.0.6.43.51`, `boot_partition=bootA`, `root_partition=rootfsA`.

### 4.2 RC6 build

Build **from the verified official template** (no invented container) and
replace only:

| Segment | RC6 replacement |
|---|---|
| both `boot.fex` | official 54.20 `kernel` (10,969,088 B, SHA-256 `f2c44754…4b8e`) |
| `boot_package.fex` | official 54.20 `uboot` (1,015,808 B, SHA-256 `75cafea0…4b8e`, same `sunxi-package` format/size) |
| both `rootfs.fex` | audited RC6 `rootfs-rc6.sqsh` (490,389,504 B; fits the 512 MiB rootfs partitions with 46,481,408 B headroom) |
| both `env.fex` | template env with `swu_version` set to `1.0.6.54.26`; flags byte preserved; CRC32 recomputed |
| `Vboot.fex`, `Vrootfs.fex`, `Venv.fex` | recomputed V checksums; `Vboot-resource` must still verify unchanged |

All other segments (sys_config, dtb, sys_partition, boot0, boot-resource,
sunxi_gpt/mbr, tools, …) stay byte-identical to the official template.
Offsets/lengths are recomputed sequentially from `0xA800`: each stored length
is rounded up to 16 bytes, each following offset is rounded up to 1024 bytes,
the gaps are filled with `0xCD`, `total_image_size` is updated and EOF is
padded to 4096 bytes with `0xCD` as in the template. Output name:
`t800-sonic_lcd_uart0-1.0.6.54.26.img`.

Both A/B slots receive the same RC6 system; the env boots slot A on first
install (`boot_partition=bootA`/`root_partition=rootfsA`). The RC6 rootfs is
also the exact SquashFS used inside the SWU, so the two packages install the
same system. FEL/PhoenixSuit recovery compatibility is tested by container
round-trip and content checks offline; a real burn remains an owner gate.

The builder is an offline pure-Python repacker (reference logic cross-checked
against the published IMAGEWTY v3 layout and, if available, the external
`imagewty-tool` `info` command). No network is used at build time.

## 5. Validation plan

- **Unit tests** (139 tools tests + 24 routing-proxy tests in the audited
  build): OTA policy decisions (query and JSON-body methods, synthetic
  no-update response, allowlist, unmatched paths); routing-proxy integration
  (denied request never reaches upstream, manual/factory pass through);
  IMAGEWTY parser/repacker (round-trip, alignment, V checksums, env CRC,
  immutable segments); rootfs patch tests (counts, idempotence, missing
  markers fail); RC6 hotfix integration/pin tests (exact physical-device
  hashes, modes, wrapper command, frontend patch, boot hook, template path).
- **Build**: `phase3_build_rc6.py` produces `rootfs-rc6.sqsh`,
  `release-rc6.tar.gz`, full + optional minimal SWU (`t800-…1.0.6.54.26.swu`,
  matching `config.ini`) and the standalone IMG; stock `swupdate --check`
  must report `successfully checked`.
- **Final package content audit** (`phase3h_rc6_audit.py`): directly parses
  both SWU CPIO archives and both IMG `rootfs.fex` slots, confirms every
  embedded rootfs equals `rc6.sqsh`, and checks every validated RC4/RC5
  hotfix file, startup gate, health matcher, BootGuide set, OTA rule,
  preserved manual/recovery file and expected RC5→RC6 difference.
- **Rootfs assertions**: OTA guard flag in init, three ThingsBoard modules
  patched, `/etc/hosts` sink entry, policy marker, both rootfs copies in IMG
  equal the RC6 SquashFS, kernel/uboot match 54.20, only expected segments
  changed, partition fit, all V checksums and env CRC valid, all tests pass.
- **Persistence**: static proof that policy files are in the read-only rootfs
  and untouched by `recovery.sh` (`/overlay/*`, `/mnt/UDISK/*` only), and
  that the init script always passes the guard flag on every boot. Physical
  reboot/factory-reset validation stays an owner gate.
- **Leakage scan**: reuse the existing release scan (owner data/credentials
  must not be present in the distributable rootfs/SWU/IMG descriptors).
- **Not claimed**: no physical install of RC6 SWU, no FEL/PhoenixSuit burn,
  no reboot or factory reset on the live device, no printer MCU change.

## 6. Build invocation (target)

```text
phase3_build_rc6.py
  --runtime <runtime-bundle-c3.tar.gz>
  --official-rootfs <official-1.0.6.54.20-rootfs>
  --official-swu-dir <extract-1.0.6.54.20/swu>
  --bootguide-assets <bootguide-stage>
  --recovery-template <t800-sonic_lcd_uart0-1.0.6.43.51.img>
  --work <new rc6 work dir>
```

`phase3_build_rc6.py` enables `--ota-isolation` and `--validated-hotfixes`
by default. Inputs are the pinned RC4/RC5 inputs; the work directory must be new. Outputs
stay under `--work`; private copies/checksums go outside Git in the existing
`artifacts/phase3c/private/rc6/` layout and a sanitized release summary is
committed under `revival/artifacts/`.

## 7. Remaining physical gates (owner approval required)

1. Flash RC6 SWU (or FEL/PhoenixSuit IMG) on a **separately approved** device;
   verify boot, slot layout, health, original UI, manual USB update path and
   OTA isolation after reboot and factory reset.
2. Verify the IMG burn through FEL/PhoenixSuit end-to-end and recovery after a
   failed/aborted install.
3. Preserve slot A and the legacy backup as before; no printer MCU flash.
