# Phase 3H — RC6 final release audit and GO/NO-GO

> **RC7 erratum:** this is an offline RC6 artifact audit, not physical
> acceptance. The subsequent read-only physical audit failed on runtime
> activation, overlay shadowing and OTA enforcement. Slot-A preservation from
> bootB was also incorrect for the stock A/B updater. RC6 is superseded by
> [PHASE3I_RC7_RELEASE_REPORT.md](PHASE3I_RC7_RELEASE_REPORT.md).

**Date:** 2026-12-25 (Europe/Berlin)
**Branch:** `phase2d/native-builder-corrections`
**Verdict:** **GO for separately-approved physical acceptance only** —
not physically validated. **NO-GO** for an unapproved flash, a public
release, or any claim of physical compatibility until the owner gates below
pass.

Audited evidence:
[final audit JSON](../artifacts/phase3h/rc6-final-release-audit.json) ·
[release summary](../artifacts/phase3h/rc6-release-summary.json) ·
[compact offline validation](../artifacts/phase3h/rc6-offline-validation.json) ·
[release leakage scan](../artifacts/phase3h/rc6-release-scan.json) ·
[installation and physical acceptance guide](PHASE3H_RC6_ACCEPTANCE_GUIDE.md) ·
[release report](PHASE3H_RC6_RELEASE_REPORT.md)

## 1. Why the audit rebuilt RC6

The first RC6 build (`rc6.sqsh` `9c8ee5c2…a08a1`, full SWU
`5606ed1c…ecd64`, minimal SWU `700fd675…18bf`, IMG `ea61589f…2b38f`) was
reported as containing every RC4/RC5 hotfix. The final package-content audit
found that claim false: the extracted RC6 rootfs matched RC5 except for the
RC6 OTA/release additions. It was missing:

- the physical Qt bridge adapter and builder service wrapper;
- the builder init command that launches that wrapper;
- the patched FirmwareTools frontend chunk (failure handling and `qt_request`
  relay);
- the all-slot `virtual_sdcard` reconciler, its `runtime_boot.sh` hook and
  the canonical default `cx_printer.cfg` template.

The pre-audit work and bundle were preserved, not silently discarded:

- `<workspace>/artifacts/phase3c/private/rc6-preaudit-9c8ee5c2/`;
- `<wsl>:/root/phase3h-rc6-build-preaudit/`;
- `<wsl>:/root/phase3h-rc6-verify-rootfs-preaudit/`.

**Do not flash the pre-audit bundle.** The audited rebuild supersedes it.

## 2. Embedded hotfix verification

`revival/tools/phase3h_rc6_hotfixes.py` applies the same patch and verify
functions validated on the physical SonicPad, during offline rootfs assembly.
`phase3_build_rc6.py` enables `--validated-hotfixes` by default;
`phase3_rootfs.py` fails the build if the resulting files differ from the
physical-device hashes. The audit re-checked the extracted final rootfs
independently:

| Validated fix | Rootfs path(s) | Observed bytes | Observed SHA-256 | Audit |
|---|---|---:|---|---|
| Physical Qt → v0.14 adapter | `usr/lib/sonicpad/phase3f_qt_bridge_compat.py` | 13,607 | `1538e6a1…b34c69d` | present, mode 0644 |
| Builder service wrapper | `usr/lib/sonicpad/mcu_builder.service_compat.py` | 4,235 | `10acd466…bb704f` | present, mode 0755 |
| Builder init wrapper command | `etc/init.d/sonicpad-builder` | 1,711 | `480068e6…294823` | exact wrapper command, health token `mcu_builder.service` preserved |
| Frontend `qt_request` relay and failure handling | `usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js` | 101,872 | `5ccfcdd5…208016` | present; success, failed-status, timeout and immediate-POST-error paths patched |
| All-slot `virtual_sdcard` reconciler | `usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py` | 13,495 | `b73ca7c0…82e1d8` | present, mode 0755 |
| Boot-time reconciler hook | `usr/lib/sonicpad/runtime_boot.sh` | 6,503 | `bd5bfd69…c48b35e` | one hook before Klipper/Moonraker start; runs on every boot |
| Canonical default template | `usr/share/klipper-brain/printer_config/config/cx_printer.cfg` | 55 | `7814e00e…440d1d` | `path: /mnt/UDISK/.crealityprint/upload` |
| 300-second runtime-ready gate | all 11 init scripts (`sonicpad-*`, Klipper/Moonraker slots) | — | — | 11/11 present, no 60-second gate |
| Normalized Moonraker health matcher | `usr/lib/sonicpad/health_supervisor.py` | — | — | normalized `os.path.normpath(os.fsencode(...))` present |
| Generated BootGuide v0.14 assets | `usr/share/klipper-brain/printer_config/firmware/` | — | — | 18 generated files + 2 directory assets verified against manifest |
| Legacy MCU quarantine | `usr/share/klipper-brain/legacy-mcu-quarantine/` | — | — | 32 quarantined files + manifest count |

The RC4 slot-A overlay delegation guard is intentionally **not** embedded:
it protects a runtime overlay repair on a shared writable overlay. RC6 puts
the underlying fixed scripts in the read-only release rootfs, so it does not
need that overlay guard. The live-only apply/rollback tools remain reference
and validation tools; their exact resulting bytes are what is embedded here.

## 3. Both installation packages carry the audited rootfs

The audit parsed the full and minimal SWU CPIO archives directly and read
both `rootfs.fex` slots of the PhoenixSuit IMG. Every embedded rootfs payload
is byte-hash-identical to the validated `rc6.sqsh`:

| Package | File bytes | Package SHA-256 | Embedded rootfs location | Rootfs SHA-256 |
|---|---:|---|---|---|
| `rc6.sqsh` | 490,389,504 | `9bdd6e72…108aac0b` | validated source image | `9bdd6e72…108aac0b` |
| Full SWU | 502,379,008 | `29982927…edd8940a` | CPIO `rootfs` at offset 11,989,052, 490,389,504 B | `9bdd6e72…108aac0b` |
| Minimal-write SWU | 501,362,688 | `eb9743ea…c797885` | CPIO `rootfs` at offset 10,972,684, 490,389,504 B | `9bdd6e72…108aac0b` |
| PhoenixSuit IMG | 1,010,188,288 | `d8542c18…aa35cd` | `rootfs.fex` slots at offsets 29,407,232 and 519,797,760, each 490,389,504 B | `9bdd6e72…108aac0b` |

Because the embedded rootfs bytes are identical in every package, all
hotfix files verified in §2 are present in the full SWU, minimal-write SWU
and **both** standalone-IMG rootfs slots. Both SWUs were also checked by the
stock `swupdate --check` (`successfully checked`). The IMG passed the
IMAGEWTY structural check: 41 entries, 8 valid V checksums, 2 valid env CRCs,
26 immutable payloads matched, and 46,481,408 bytes of headroom in each
512 MiB rootfs slot.

Full checksums and config metadata are in the
[release summary](../artifacts/phase3h/rc6-release-summary.json); private
bundle checksums are in `artifacts/phase3c/private/rc6/SHA256SUMS` (11/11 OK).

## 4. OTA isolation and factory-reset persistence

Static package checks passed:

- `/etc/init.d/sonicpad-routing-proxy` carries exactly one
  `--ota-isolation` flag (`--dynamic-origin --ota-isolation`).
- `/etc/sonicpad-ota-isolation.json` is schema
  `sonicpad-ota-isolation/1`, `enabled: true`, and its 10-method
  manual-USB/factory allowlist equals the runtime proxy constant.
- `/etc/hosts` contains exactly one
  `0.0.0.0 upgrade-pkg-yjy.creality.com` sink line.
- Each of the three ThingsBoard modules contains exactly three same-length
  `8005/settings/system_upgrade` redirects and no `8003`/`8004` occurrence
  for that path.
- The five manual/recovery files
  (`S99swupdate_autorun`, `swupdate_cmd.sh`, `swupdate_cmd_ab.sh`,
  `recovery.sh`, `system_upgrade_command.yaml`) are byte-identical to RC5.
- In the unchanged vendor `recovery.sh`, `system_path=/overlay/` is cleared
  with `rm -rf ${system_path}/*` and `user_path=/mnt/UDISK/` with
  `rm -rf ${user_path}/*`. The OTA marker, service flag, patched modules and
  `/etc/hosts` entry live inside the read-only SquashFS rootfs, so a factory
  reset does not remove them. Reboot and reset persistence is therefore
  proven **statically**; the live replay remains an owner gate.

The full source audit and policy rationale are in
[the RC6 release plan](PHASE3H_RC6_RELEASE_PLAN.md).

## 5. Offline validation and limitations

- Phase 3 tools suite: **139 tests, OK** (including 5 new RC6 hotfix
  build-integration tests).
- Routing-proxy suite: **24 tests, OK**.
- Final package-content audit: **PASS**; release-rootfs diff versus RC5
  contains only the expected 11 changed, 6 added and 2 removed files.
- Leakage scan: **OK**, 21,683 files scanned, zero unresolved hits, five known
  benign stock PEM-format strings, 45 files over 4 MiB not content-scanned.
- The check is offline and static (plus stock `swupdate --check`). It does
  not prove a real boot, real FEL/PhoenixSuit burn, real factory reset,
  real printer bridge round-trip or real OTA network path.

## 6. Physical acceptance procedure (approval required)

The detailed operator checklist is in the
[RC6 installation and physical acceptance guide](PHASE3H_RC6_ACCEPTANCE_GUIDE.md).
The required order is:

1. **Owner approval gate.** Obtain explicit approval naming the exact device,
   the chosen package (full SWU, minimal-write SWU or IMG), and whether a
   reboot, factory reset or printer-MCU action is in scope. No approval from
   an earlier RC was reused.
2. **Preflight.** Verify the selected private files against `SHA256SUMS`,
   keep the verified backup and slot-A legacy fallback, confirm the idle/
   update-free state, and record timestamps, boot env and health.
3. **USB path (after approval).** Use only the matching SWU + `config.ini`
   pair (same directory). Do not interrupt power/USB. After the install,
   verify the RC6 release marker, slot/env state, health, original UI,
   FirmwareTools Generate → Export, virtual_sdcard paths across slots 1–4,
   and OTA behavior. Then reboot and re-check.
4. **Factory-reset path (separately approved).** Re-check original UI,
   health, OTA flag/no-update/denied methods, ThingsBoard redirects,
   manual-USB helper availability and preserved data layout after reset.
5. **PhoenixSuit/FEL path (separately approved).** Burn the audited IMG on a
   separately selected device, then test normal boot and recovery from an
   interrupted install only under that approved plan.
6. **Stop conditions.** Stop and recover on any checksum/format error,
   unbootable device, unhealthy state, missing OTA guard, unexpected printer
   activity or wrong slot/env. Do not retry a second flash without new
   evidence and approval.

No step above was executed on hardware during the rebuild or this audit.
The live SonicPad remained on RC4 slot B, slot A remained the legacy
V1.11.04 fallback, and no SWU, IMG, reboot, factory reset or printer-MCU
action was performed.
