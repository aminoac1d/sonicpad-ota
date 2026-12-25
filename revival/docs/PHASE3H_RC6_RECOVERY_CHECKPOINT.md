# Phase 3H — RC6 recovery checkpoint

**Recovered:** 2026-12-25 (Europe/Berlin)  
**Branch:** `phase2d/native-builder-corrections`  
**Scope:** sanitized context recovery before continuing RC6

## 1. Session history recovered

The prior main SonicPad session (`session-f656d675…`) completed the
physical Ender-3 S1 Plus MCU acceptance milestone and then stopped after the
provider rejected a context containing NUL characters. The owner accepted the
milestone, asked to stop further print tuning, and directed the work to RC6:
USB SWU, standalone PhoenixSuit IMG and Creality online-OTA isolation. No
physical flashing was authorized by that directive.

Two research subagents (`3646e6d7…` `ota-audit`, `7f310782…`
`phoenix-research`) died on the same NUL error before returning final reports.
Their partial tool findings were preserved and folded into the RC6 plan.

The next main session (`session-ee6b6e27…`) recovered those findings,
reconciled local/GitHub state, wrote `PHASE3H_RC6_RELEASE_PLAN.md` and pushed
it as `6e409e5`. It stopped during the read-only PhoenixSuit format probe
(immediately after inspecting `dlinfo.fex` and the `boot_package.fex`
contents), before writing any implementation. Its three later turns all failed
on the same provider NUL error.

This continuation imported only sanitized, bounded summaries. Raw binary/tool
output was never put into context; recovered text replaced NUL and other
control characters, and all commands went through `tmp/safe_exec.py` where
raw subprocess output was possible. The old transcripts remain local and are
not part of this repository.

## 2. State at the start of this continuation

- Local and GitHub both contained `6e409e5` (RC6 plan) on top of `a96d5ed`
  (recovered MCU/SD evidence) and `506884a` (owner roadmap).
- The live SonicPad remained on RC4 slot B with the validated persistent
  overlay hotfix. Slot A remained the preserved legacy V1.11.04 fallback.
- RC5 existed only as an offline candidate and had never been flashed.
- No RC6 implementation, build wrapper, PHOENIX IMG repacker, OTA policy
  enablement or tests existed yet; those were the pending tasks.
- Pre-existing untracked `__pycache__` directories were left untouched.

## 3. Recovered physical-acceptance decisions

- The generated `v0.14.0+c9559fa-20261224_215947-spad-d399` MCU image
  (`10C98222…ECDA47`, 36,444 bytes) was accepted on Ender-3 S1 Plus only
  after the card was rebuilt as MBR, FAT32/4096, with short name
  `F10c98222.bin`; homing, controlled heating and a small first-layer print
  completed.
- After the test the owner-side printer USB link disappeared and Klipper
  entered `shutdown` with the print `complete`; health remained
  `healthy:true`. Further motion/heating/printing was intentionally stopped.
- The owner accepted the physical functional milestone and directed further
  effort to RC6, not print tuning.

## 4. Subagent findings recovered

### OTA isolation audit

- Stock manual USB paths are `/etc/init.d/S99swupdate_autorun`, `/sbin/swupdate_cmd.sh`
  and `/sbin/swupdate_cmd_ab.sh`; these must remain untouched.
- Vendor `CrealityPrint/settings/models.cpython-37.so` contains
  `SystemUpgradeModule` / `FirmWareUpdateModule`:
  `get_system_upgrade_info`, `start_system_upgrade`, `start_system_install`,
  `get_firmware_upgrade_info`, `download_firmware_upgrade_file`,
  manual-USB helpers `udisk_upgrade_file` / `udisk_ignore_upgrade` and
  `restore_factory`. Endpoints include `/settings/system_upgrade/`,
  `/settings/firmware/upgrade/`, `/api/server_upgrade/*` and
  `/upgrade/firmware/version/`.
- The original frontend starts with `GET /settings/system_upgrade/?method=get_system_upgrade_info`.
  A valid response with `current_version == version` (and debug flag false)
  shows no update dialog. It does not use `/settings/firmware/upgrade/`.
- Three ThingsBoard modules contain direct localhost upgrade URLs, bypassing
  nginx: `printer/master_cxthingsboard.cpython-37.so` (three
  `8004/settings/system_upgrade` markers), and `multi_cxthingsboard…` plus
  `cxthingsboard…` (three `8003/settings/system_upgrade` markers each).
- Manual USB methods used by the frontend include `udisk_upgrade_file`,
  `udisk_ignore_upgrade`, `udisk_update_faq`, `udisk_update_faq_complete`;
  factory reset uses `restore_factory`. The remaining allowlisted UI helper
  names were retained in the plan's policy.
- `S99swupdate_autorun`/`swupdate_cmd*` only run boot-time updates when the
  legitimate update flow sets `swu_mode`. `restore_factory`/`recovery.sh`
  clears `/overlay/*` and `/mnt/UDISK/*`, not the read-only rootfs.

### PhoenixSuit / IMAGEWTY research

- Official template `t800-sonic_lcd_uart0-1.0.6.43.51.img` is a 921,485,312
  byte IMAGEWTY v3 container (`header_version=0x300`,
  `file_header_length=1024`, `num_files=41`, data starting at `0xA800`).
- `boot.fex` (two copies) is the official 54.20 kernel;
  `boot_package.fex` is the official 54.20 `uboot` boot package;
  both `rootfs.fex` entries can take the same RC6 SquashFS.
- `env.fex` is an env payload with CRC32 at bytes 0..3, flag byte 4 =
  `0x01`, then NUL-separated variables; only `swu_version` needs updating and
  the CRC is recomputed. Both environment copies are byte-identical.
- Each `V*.fex` is a 4-byte little-endian sum of 32-bit LE words of the
  preceding matching payload, with 12 bytes of no-op padding in its 16-byte
  stored slot.
- Direct verification against the template corrected the initial plan's
  alignment wording: **stored payload lengths round to 16 bytes, each next
  file starts at the next 1024-byte boundary, all 22 inter-file gaps and the
  EOF padding are `0xCD`, and EOF rounds to 4096 bytes**. The plan was
  corrected before implementation.
- The partition map grants each rootfs slot 512 MiB (`1,048,576` sectors);
  the RC6 SquashFS fits with 46,485,504 bytes headroom.

## 5. Decisions carried forward

- Keep the manual USB update path, factory reset, FEL/PhoenixSuit recovery,
  original UI, Klipper/Moonraker and unrelated cloud functions.
- Enforce OTA isolation in the routing proxy (enabled only by the RC6 service
  argument), redirect the three bypass modules to port 8005 at the same byte
  length, add the dedicated package-host sink to `/etc/hosts` as a secondary
  layer, and write an in-rootfs policy marker.
- Build the standalone IMG from the verified official template with a
  pure-Python streaming repacker; never invent a container or disable checks.
- Stop before any physical SWU/IMG install, FEL burn, reboot, factory reset or
  printer MCU action until separately approved.

## 6. Status after the design/build continuation (superseded)

- Implementation and unit tests are committed and pushed as `f5b186d`.
- Offline RC6 rootfs, full/minimal SWU, standalone IMG and private checksums
  were built and validated; evidence, report and acceptance guide are pushed
  as `678f3e0`. See [the RC6 release report](PHASE3H_RC6_RELEASE_REPORT.md)
  and [the offline summary](../artifacts/phase3h/rc6-release-summary.json).
- That build passed the gates it ran, but its report incorrectly claimed the
  validated RC4/RC5 hotfixes were embedded; the next final content audit
  found them absent. Those artifacts are now superseded and preserved
  separately as described below. No device or printer was accessed or
  modified while building RC6.

## 7. Final audit recovery and audited rebuild

The next main session (`session-b1baca5a…`) received the owner’s final RC6
release-audit instruction: verify every validated RC4/RC5 hotfix in both
installation packages, verify OTA isolation/factory-reset persistence, and
prepare physical acceptance procedures with a GO/NO-GO. Its audit found the
blocker: the `9c8ee5c2…` RC6 build/RC5 trees lacked the Qt bridge
adapter/wrapper and builder init command, the patched frontend chunk, and the
virtual_sdcard reconciler/boot hook/default-template fix. The provider then
rate-limited that session before implementation; subsequent turns failed on a
rate limit and a bad model-switch compaction.

This continuation recovered the sanitized audit turn, cross-checked local and
GitHub state (both at `9b05ff8`), and continued from that exact blocker:

- added `revival/tools/phase3h_rc6_hotfixes.py` to apply the already-validated
  hotfix patch/verify code during rootfs assembly and reject any drift from
  the physical-device hashes;
- wired `--validated-hotfixes` into `phase3_rootfs.py`, `phase3_build_rc4.py`
  and by default into `phase3_build_rc6.py`;
- added the final offline package audit `revival/tools/phase3h_rc6_audit.py`
  and five build-integration tests (`test_phase3h_rc6_hotfixes.py`);
- preserved the pre-audit bundle at
  `artifacts/phase3c/private/rc6-preaudit-9c8ee5c2/` and the pre-audit WSL
  work/verification trees, then rebuilt from the unchanged pinned inputs;
- regenerated the manifests, sanitized release evidence, final audit,
  acceptance guide and release report.

The audited rebuild is:

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| `rc6.sqsh` | 490,389,504 | `9bdd6e72495671fd3de9ce1270681097ee039a47961d3844b78aeedf108aac0b` |
| Full SWU | 502,379,008 | `29982927fde801125b201b21dd97c6f78c038cd0d90ba1920fa0f112edd8940a` |
| Minimal SWU | 501,362,688 | `eb9743ea1fe34ab31ceff858279fca46fab478b6feca99b4efa04b794c797885` |
| PhoenixSuit IMG | 1,010,188,288 | `d8542c18ec0929a104d9fb5824301aab2e464b90e9430b56afaef65859aa35cd` |

The final audit passed: **139 tools tests + 24 routing-proxy tests OK**,
stock `swupdate --check` passed for both SWUs, direct CPIO/IMG payload hashes
confirm the identical audited rootfs in every package, all hotfix files match
the exact physical-device hashes, OTA isolation/factory-reset persistence
passes static checks, and the release leakage scan is clean. The verdict is
**GO for separately-approved physical acceptance only**; no flash, burn,
reboot, factory reset or printer-MCU action has occurred. See
[PHASE3H_RC6_FINAL_RELEASE_AUDIT.md](PHASE3H_RC6_FINAL_RELEASE_AUDIT.md) and
[PHASE3H_RC6_ACCEPTANCE_GUIDE.md](PHASE3H_RC6_ACCEPTANCE_GUIDE.md).

All code/offline-documentation tasks are complete again. The only remaining
items are the explicit owner-gated physical steps in the final audit and
acceptance guide.
