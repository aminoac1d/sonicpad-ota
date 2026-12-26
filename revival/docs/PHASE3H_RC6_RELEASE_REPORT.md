# Phase 3H — RC6 consolidated release report

> **RC7 erratum:** the physical read-only audit found RC6 booted on slot A
> with runtime `current -> releases/rc4`, stale overlay init scripts and OTA
> enforcement inactive. The A/B updater behavior recorded here as preserving
> slot A was misstated. RC6 is historical evidence and is superseded by
> [PHASE3I_RC7_RELEASE_REPORT.md](PHASE3I_RC7_RELEASE_REPORT.md).

**Date:** 2026-12-25  
**Branch:** `phase2d/native-builder-corrections`  
**Status:** offline build and final release audit complete; **GO for
separately-approved physical acceptance only**. **Not flashed, booted or
physically accepted.**

Final audit and GO/NO-GO: [PHASE3H_RC6_FINAL_RELEASE_AUDIT.md](PHASE3H_RC6_FINAL_RELEASE_AUDIT.md) ·
operator checklist: [PHASE3H_RC6_ACCEPTANCE_GUIDE.md](PHASE3H_RC6_ACCEPTANCE_GUIDE.md)

## 1. Outcome

The audited RC6 release is built from the verified official 1.0.6.54.20 base
and the validated RC4/RC5 runtime, BootGuide, bridge, wait-gate, health and
virtual-SD-card changes. It adds the two planned RC6 deliverables and the
online-OTA isolation policy, and **embeds the validated RC4/RC5 hotfix bytes
that the first RC6 build had omitted**:

| Artifact | Version | Bytes | SHA-256 |
|---|---|---:|---|
| `rc6.sqsh` (shared rootfs) | `1.0.6.54.26-rc6` | 490,389,504 | `9bdd6e72495671fd3de9ce1270681097ee039a47961d3844b78aeedf108aac0b` |
| Full USB SWU | `1.0.6.54.26` | 502,379,008 | `29982927fde801125b201b21dd97c6f78c038cd0d90ba1920fa0f112edd8940a` |
| Minimal-write USB SWU (no U-Boot write) | `1.0.6.54.26` | 501,362,688 | `eb9743ea1fe34ab31ceff858279fca46fab478b6feca99b4efa04b794c797885` |
| Standalone PhoenixSuit IMG | `1.0.6.54.26` | 1,010,188,288 | `d8542c18ec0929a104d9fb5824301aab2e464b90e9430b56afaef65859aa35cd` |
| Release seed archive | `rc6` | 103,283,952 | `1cee16408fbf03cf59db6a6ee1864471aaa4e0003b46ea326997ca6356894cc4` |

The private release bundle is outside Git at
`artifacts/phase3c/private/rc6/` in the workspace, with `SHA256SUMS`
covering 11 files (all verified). The image and both SWUs embed the **same**
`rc6.sqsh` bytes. The private `rc5/` and `rc4/` bundles remain untouched.

### Superseded pre-audit build

The earlier RC6 build (`9c8ee5c2…a08a1`, full `5606ed1c…ecd64`, minimal
`700fd675…18bf`, IMG `ea61589f…2b38f`) was found by the final content audit
to lack the physical Qt bridge adapter/wrapper and init hook, the patched
frontend failure handling, and the virtual_sdcard reconciler/hook/template.
It was **not** silently overwritten: it is preserved at
`artifacts/phase3c/private/rc6-preaudit-9c8ee5c2/` and
`<wsl>:/root/phase3h-rc6-build-preaudit/`. **Do not flash the pre-audit
bundle.** The full audit and forensic result are in
[PHASE3H_RC6_FINAL_RELEASE_AUDIT.md](PHASE3H_RC6_FINAL_RELEASE_AUDIT.md).

Full machine-readable data:

- [final release audit](../artifacts/phase3h/rc6-final-release-audit.json)
- [RC6 summary](../artifacts/phase3h/rc6-release-summary.json)
- [compact validation](../artifacts/phase3h/rc6-offline-validation.json)
- [release leakage scan](../artifacts/phase3h/rc6-release-scan.json)
- [rootfs manifest](../artifacts/phase3h/rc6-rootfs-manifest.json)
- [full SWU manifest](../artifacts/phase3h/rc6-swu-manifest.json)
- [minimal SWU manifest](../artifacts/phase3h/rc6-swu-minimal-manifest.json)
- [IMG manifest](../artifacts/phase3h/rc6-img-manifest.json)

## 2. What changed in source

### 2.1 RC6 feature/integration changes

| File | Change |
|---|---|
| `revival/tools/phase3h_rc6_hotfixes.py` | New build-time integration module. Applies the validated RC4/RC5 hotfix patch/verify functions to the installable tree, patches the default `cx_printer.cfg` template, and pins the resulting files to the exact physical-device hashes. Fails closed on drift. |
| `revival/tools/phase3_rootfs.py` | New `--validated-hotfixes` option; invokes the hotfix integration before manifest/SquashFS creation; records `validated_hotfixes` and resulting key-file hashes in the rootfs manifest. |
| `revival/tools/phase3_build_rc4.py` | New `--validated-hotfixes` pass-through for the shared builder. |
| `revival/tools/phase3_build_rc6.py` | Enables `--validated-hotfixes` by default alongside `--ota-isolation`; still requires the verified recovery template. |
| `revival/tools/phase3h_rc6_audit.py` | New final package-content audit: directly parses both SWU CPIO archives and both IMG rootfs slots, verifies identical rootfs payloads, hotfix presence, OTA policy, factory-reset persistence, RC5-preservation and expected rootfs differences. |
| `revival/tools/test_phase3h_rc6_hotfixes.py` | New tests for exact validated source/asset hashes, install/verify/idempotence, modes, wrapper command, frontend patch, boot hook, template path and fail-closed behavior. |
| `revival/docs/PHASE3H_RC6_*`/`revival/artifacts/phase3h/*` | Final audit report, corrected release report/plan/checkpoint/acceptance guide and sanitized evidence regenerated from the audited rebuild. |

The build-time hotfix integration source is deliberately the same code that
was validated on the physical SonicPad:

- `phase3f_qt_bridge_compat.py` (13,607 B, `1538e6a1…b34c69d`)
- `phase3f_mcu_builder_qt_service.py` (4,235 B, `10acd466…bb704f`)
- `phase3g_virtual_sdcard_fix.py` (13,495 B, `b73ca7c0…82e1d8`)
- `phase3f_qt_bridge_hotfix.py` and `phase3g_virtual_sdcard_hotfix.py` patch/verify helpers

The resulting rootfs carries the same post-hotfix hashes observed on the
device: builder init `480068e6…294823`, frontend chunk `5ccfcdd5…208016`,
`runtime_boot.sh` `bd5bfd69…c48b35e`, default template `7814e00e…440d1d`.
The audit independently inspected the extracted SquashFS and all installation
payloads: the full SWU rootfs, minimal SWU rootfs and both IMG `rootfs.fex`
slots.

### 2.2 OTA isolation and IMG (new in RC6, carried forward)

| File | Change |
|---|---|
| `revival/mcu_builder/routing_proxy.py` | Optional `--ota-isolation` guard. `get_system_upgrade_info` returns a success-shaped no-update payload without contacting the vendor backend. Non-allowlisted `/settings/system_upgrade/` methods and all `/settings/firmware/upgrade/` requests return code `1006`. Manual USB, factory-reset and cancellation methods pass unchanged. Conflicting query/body methods fail closed; paths are normalized before matching. Default is off for older labs. |
| `revival/tools/phase3_rootfs.py` | RC6 build option `--ota-isolation`; adds the service flag, patches three ThingsBoard modules (three same-length `8004/8003/settings/system_upgrade` → `8005` markers each), adds the `0.0.0.0 upgrade-pkg-yjy.creality.com` hosts sink and writes `/etc/sonicpad-ota-isolation.json`. Records patches and hotfix results in the rootfs manifest. |
| `revival/tools/phase3h_phoenix_img.py` | Streaming IMAGEWTY v3 parser/validator and standalone IMG builder. Reuses the official 41-entry template; replaces both boot, rootfs and env payloads, the boot package, and all matching V checksums; recomputes env CRC; verifies all 26 immutable payload entries. |
| `revival/tools/phase3_build_rc4.py` | Optional `--ota-isolation`, `--validated-hotfixes` and `--recovery-template`; invokes the standalone IMG builder after rootfs and both SWUs. |
| `revival/tools/phase3_build_rc6.py` | RC6 `.26` labels; enables `--ota-isolation` and `--validated-hotfixes` by default; requires the verified recovery template. |
| `revival/tools/phase3_swu.py` | `.26` → RC6 descriptor label and `sonicpad-phase3h-swu/1` schema. |
| `revival/tools/phase2d_native_builder/pins.json` | Updates the routing-proxy pin to the 26,931-byte file (`55b115cd…2bda8`). |
| Tests | `revival/tests/phase2b/test_routing_proxy.py` OTA policy/guard/allowlist tests; `test_phase3h_ota_isolation.py`, `test_phase3h_phoenix_img.py`, `test_phase3h_rc6_hotfixes.py`. |

## 3. OTA isolation policy

1. **Primary: routing proxy on 8005** — RC6's service line includes
   `--ota-isolation`. Requests to `/settings/system_upgrade/` with
   `get_system_upgrade_info` receive code `0000` and a zero-version payload
   with no download URL. All other system-upgrade methods are rejected before
   the upstream unless they are in the manual USB/factory allowlist:
   `udisk_upgrade_file`, `udisk_ignore_upgrade`, `udisk_update_faq`,
   `udisk_update_faq_cancel`, `udisk_update_faq_complete`,
   `udisk_display_upgrade`, `restore_factory`, `cancel_upgrade`,
   `clear_upgrade`, `get_system_upgrade_progess`.
   `/settings/firmware/upgrade/` is always rejected.
2. **Cloud-trigger bypass closed** — the three ThingsBoard modules that
   directly called `8004`/`8003` are same-length patched to `8005`; all other
   localhost vendor URLs were left alone.
3. **Secondary sink** — `/etc/hosts` maps only
   `upgrade-pkg-yjy.creality.com` to `0.0.0.0`; general Creality Cloud,
   MQTT and unrelated vendor functions are not blocked.
4. **Persistence** — the service flag, patched modules, hosts entry and
   `/etc/sonicpad-ota-isolation.json` live in the read-only SquashFS rootfs.
   The stock factory-reset path clears `/overlay/*` and `/mnt/UDISK/*` only,
   so the policy returns after reboot/factory reset. Physical reset
   verification is still an owner gate.
5. **Preserved on purpose** — `S99swupdate_autorun`, `swupdate_cmd.sh`,
   `swupdate_cmd_ab.sh`, `recovery.sh` and `system_upgrade_command.yaml` are
   byte-identical to RC5; manual USB, factory reset, FEL/PhoenixSuit,
   BootGuide and unrelated cloud features remain available.

The audit independently found exactly one service flag, one hosts sink line,
three same-length ThingsBoard redirects per module, and the installed marker
allowlist equal to the runtime proxy constant.

## 4. Standalone PhoenixSuit IMG

The image is built from the verified Creality recovery template
`t800-sonic_lcd_uart0-1.0.6.43.51.img` (921,485,312 bytes,
`d9247da6…4cef7`):

- both `boot.fex` → official 54.20 kernel (`f2c44754…4f9`);
- `boot_package.fex` → official 54.20 uboot boot package (`75cafea0…4b8e`);
- both `rootfs.fex` → the audited RC6 SquashFS (490,389,504 B);
- both `env.fex` → same template env with `swu_version=1.0.6.54.26` and
  recomputed CRC32;
- all V checksums recomputed; all other 26 payload entries remain
  byte-identical to the template;
- the 41-entry container remains structurally valid: 1024-byte file-header
  spacing, 16-byte stored rounding, next-file 1024-byte alignment, `0xCD`
  inter-file and EOF padding, and 4096-byte EOF alignment.

Validation confirms 41 entries, 8 valid V checksums, 2 valid env CRCs, 26
immutable payloads matched, two boot/rootfs/env replacements each plus one
boot-package replacement, and **46,481,408 bytes** of rootfs headroom in
each 512 MiB slot. Direct hash verification of both `rootfs.fex` slots and
both SWU `rootfs` CPIO entries produced the exact audited `rc6.sqsh` hash.
This is an offline container/contents proof, **not** a real FEL/PhoenixSuit
burn.

## 5. Offline validation

| Gate | Result |
|---|---|
| Phase 3 tools suite in WSL | **139 tests, OK** (`PYTHONPATH=. python3 -m unittest discover -s tools -p 'test_*.py' -v`) |
| Default/interactive routing-proxy suite in WSL | **24 tests, OK** (`PYTHONPATH=. python3 -m unittest -v tests.phase2b.test_routing_proxy`) |
| Final RC6 package audit | **PASS**, GO for separately-approved physical acceptance only |
| Stock `swupdate --check` | **passed** for both full and minimal SWUs (`successfully checked`) |
| SquashFS extraction | passed; independent rootfs checks passed |
| Same rootfs hash in SWU full, SWU minimal and both IMG slots | passed (direct CPIO/IMG payload hashes) |
| Validated RC4/RC5 hotfixes | all required files present with exact physical-device hashes; 7/7 release pins OK |
| Startup/health/BootGuide | 11/11 300-second gates; normalized matcher; 18 BootGuide assets + 2 directories; 32 quarantined legacy files |
| Manual/recovery preservation | all 5 checked scripts/configs byte-identical to RC5 |
| IMAGEWTY parser/tamper/round-trip tests | passed; alignment, V checksums, env CRC, immutable segments, partition limit |
| RC6 rootfs diff vs RC5 | only expected changes: 11 changed, 6 added, 2 removed; no unexpected |
| Release scan | **ok**, 21,683 files scanned; 0 unresolved hits; 5 known benign stock PEM strings; 45 files over 4 MiB skipped |
| Private `SHA256SUMS` | 11/11 OK |

The pre-existing `tests/phase2b/test_builder.py` legacy fixture expects a
`/configs` tree absent from this WSL checkout. It is not used as an RC6
regression gate; the routing-proxy and all Phase 3 tests above are the
applicable offline gates.

## 6. Reproduce the offline build and audit

In WSL, from the repository root, using a new work directory
`/root/phase3h-rc6-build` (the build refuses an existing directory unless its
own `--force` is supplied):

```sh
python3 revival/tools/phase3_build_rc6.py \
  --runtime '/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/runtime-bundle-c3.tar.gz' \
  --official-rootfs /root/phase2/official-1.0.6.54.20 \
  --official-swu-dir '/mnt/h/Ai projects/SonicPad/artifacts/firmware/extract-1.0.6.54.20/swu' \
  --bootguide-assets /root/phase3f-build/bootguide-stage \
  --recovery-template '/mnt/h/Ai projects/SonicPad-private/phase1/official/t800-sonic_lcd_uart0-1.0.6.43.51.img' \
  --work /root/phase3h-rc6-build
```

Extract the built SquashFS to a fresh directory and run the committed final
audit:

```sh
unsquashfs -d /root/phase3h-rc6-verify-rootfs /root/phase3h-rc6-build/rootfs-rc6.sqsh
cd revival
PYTHONPATH=. python3 tools/phase3h_rc6_audit.py \
  --work /root/phase3h-rc6-build \
  --rootfs /root/phase3h-rc6-verify-rootfs \
  --rc5-rootfs /root/phase3f-rc5-build/rootfs-rc5 \
  --out /tmp/rc6-final-audit.json
```

Then verify `artifacts/phase3c/private/rc6/SHA256SUMS` with
`sha256sum -c SHA256SUMS`. The build and audit use no device, USB or block
device.

## 7. Physical gates still open

1. Obtain separate explicit owner approval for the exact device and audited
   package before any install, burn, reboot, factory reset or printer action.
   Verify the target backup, slot A legacy fallback, idle/update-free state
   and audited hashes first.
2. Install the RC6 full or minimal-write SWU only after that approval; verify
   boot, slot/env state, health, original UI, BootGuide/bridge Generate →
   Export, virtual_sdcard reconciliation on all four slots and manual USB
   behavior.
3. After a separately-approved reboot and factory reset, re-check the
   original UI, health, `--ota-isolation` service flag, zero-version
   no-update response, blocked online actions, ThingsBoard redirects,
   preserved manual USB helpers and data layout.
4. Verify the standalone IMG end-to-end through FEL/PhoenixSuit on a
   separately approved device, including recovery after an interrupted
   install. No FEL entry/burn or device reset has been performed.
5. Do not interrupt power/USB while an approved install is running. The
   working SonicPad and printer MCU have not been touched by this RC6 build
   or audit.
