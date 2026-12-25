# Phase 3H — RC6 consolidated release report

**Date:** 2026-12-25  
**Branch:** `phase2d/native-builder-corrections`  
**Status:** offline build and validation complete; **not flashed, booted or
physically accepted**

## 1. Outcome

RC6 is built from the verified official 1.0.6.54.20 base and the unchanged
RC4/RC5 runtime, BootGuide, bridge, wait-gate, health and virtual-SD-card
changes. It adds exactly the two planned RC6 deliverables and the new
online-OTA isolation policy:

| Artifact | Version | Bytes | SHA-256 |
|---|---|---:|---|
| `rc6.sqsh` (shared rootfs) | `1.0.6.54.26-rc6` | 490,385,408 | `9c8ee5c25934fdc38c8a5c347432928710b8854ee9aed89025b091fd107a08a1` |
| Full USB SWU | `1.0.6.54.26` | 502,374,912 | `5606ed1c5f8e1b4562361e1c8893bd639ec9b17a79c4120754605d7407fecd64` |
| Minimal-write USB SWU (no U-Boot write) | `1.0.6.54.26` | 501,358,592 | `700fd67589b171b117693f926b0ebae32851a143e512717934c214ea6f0418bf` |
| Standalone PhoenixSuit IMG | `1.0.6.54.26` | 1,010,180,096 | `ea61589f67b904e65b45bd930386e10096ba9b7df7913313e9cf60e9b6a2b38f` |

The private release bundle is outside Git at
`artifacts/phase3c/private/rc6/` in the workspace, with `SHA256SUMS`
covering 11 files (all verified). The image and both SWUs embed the **same**
`rc6.sqsh` bytes. The private `rc5/` and `rc4/` bundles remain untouched.

Full machine-readable data:

- [RC6 summary](../artifacts/phase3h/rc6-release-summary.json)
- [top-level validation](../artifacts/phase3h/rc6-offline-validation.json)
- [release leakage scan](../artifacts/phase3h/rc6-release-scan.json)
- [rootfs manifest](../artifacts/phase3h/rc6-rootfs-manifest.json)
- [full SWU manifest](../artifacts/phase3h/rc6-swu-manifest.json)
- [minimal SWU manifest](../artifacts/phase3h/rc6-swu-minimal-manifest.json)
- [IMG manifest](../artifacts/phase3h/rc6-img-manifest.json)

## 2. What changed in source

| File | Change |
|---|---|
| `revival/mcu_builder/routing_proxy.py` | Optional `--ota-isolation` guard. `get_system_upgrade_info` returns a success-shaped no-update payload without contacting the vendor backend. Non-allowlisted `/settings/system_upgrade/` methods and all `/settings/firmware/upgrade/` requests return code `1006`. Manual USB, factory-reset and cancellation methods pass unchanged. Conflicting query/body methods fail closed; paths are normalized before matching. Default is off for older labs. |
| `revival/tools/phase3_rootfs.py` | RC6 build option `--ota-isolation`; adds the service flag, patches three ThingsBoard modules (three same-length `8004/8003/settings/system_upgrade` → `8005` markers each), adds the `0.0.0.0 upgrade-pkg-yjy.creality.com` hosts sink and writes `/etc/sonicpad-ota-isolation.json`. Records patches in the rootfs manifest; adds RC6 manifest schema. |
| `revival/tools/phase3h_phoenix_img.py` | New streaming IMAGEWTY v3 parser/validator and standalone IMG builder. Reuses the official 41-entry template; replaces both boot, rootfs and env payloads, the boot package, and all matching V checksums; recomputes env CRC; verifies all 26 immutable payload entries. |
| `revival/tools/phase3_build_rc4.py` | Optional `--ota-isolation` and `--recovery-template`; invokes the standalone IMG builder after the rootfs and both SWUs. |
| `revival/tools/phase3_build_rc6.py` | New reproducer with RC6 `.26` labels and `--ota-isolation` default; requires the verified recovery template. |
| `revival/tools/phase3_swu.py` | `.26` → RC6 descriptor label and `sonicpad-phase3h-swu/1` schema. |
| `revival/tools/phase2d_native_builder/pins.json` | Updates the routing-proxy pin to the new 26,931-byte file (`55b115cd…2bda8`). |
| Tests | `revival/tests/phase2b/test_routing_proxy.py` adds OTA policy/guard/allowlist/path-normalization tests; `revival/tools/test_phase3h_ota_isolation.py` and `test_phase3h_phoenix_img.py` add rootfs-policy and IMG round-trip/tamper tests. The routing-proxy BootGuide path normalization now uses POSIX semantics in the guard, which also fixes the Windows test harness. |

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

The built rootfs verification independently found exactly one service flag,
one hosts sink line, three same-length ThingsBoard redirects per module, and
the installed marker allowlist equal to the runtime proxy constant.

## 4. Standalone PhoenixSuit IMG

The image is built from the verified Creality recovery template
`t800-sonic_lcd_uart0-1.0.6.43.51.img` (921,485,312 bytes,
`d9247da6…4cef7`):

- both `boot.fex` → official 54.20 kernel (`f2c44754…4f9`);
- `boot_package.fex` → official 54.20 uboot boot package (`75cafea0…4b8e`);
- both `rootfs.fex` → the RC6 SquashFS above;
- both `env.fex` → same template env with `swu_version=1.0.6.54.26` and
  recomputed CRC32;
- all V checksums recomputed; all other 26 payload entries remain
  byte-identical to the template;
- the 41-entry container remains structurally valid: 1024-byte file-header
  spacing, 16-byte stored rounding, next-file 1024-byte alignment, `0xCD`
  inter-file and EOF padding, and 4096-byte EOF alignment.

Validation confirms 41 entries, 8 valid V checksums, 2 valid env CRCs, 26
immutable payloads matched, two boot/rootfs/env replacements each plus one
boot-package replacement, and 46,485,504 bytes of rootfs headroom in each
512 MiB slot. This is an offline container/contents proof, **not** a real
FEL/PhoenixSuit burn.

## 5. Offline validation

| Gate | Result |
|---|---|
| Phase 3 tools suite in WSL | **134 tests, OK** (`PYTHONPATH=. python3 -m unittest discover -s tools -p 'test_*.py' -v`) |
| Default/interactive routing-proxy suite in WSL | **24 tests, OK** (`PYTHONPATH=. python3 -m unittest -v tests.phase2b.test_routing_proxy`) |
| Stock `swupdate --check` | **passed** for both full and minimal SWUs (`successfully checked`) |
| SquashFS image extraction | passed; independent rootfs checks passed |
| Same rootfs hash in SWU full, SWU minimal and IMG | passed |
| Rootfs content checks | 11/11 300-second gates; 18 BootGuide assets + 2 directories; 32 quarantined legacy files; normalized health matcher present |
| Manual/recovery preservation | all 5 checked scripts/configs byte-identical to RC5 |
| IMAGEWTY parser/tamper tests | passed: round-trip, alignment, V checksums, env CRC, immutable segments, partition limit |
| Release scan | **ok**, 21,680 files scanned; 0 unresolved hits; 5 known benign stock PEM strings; 45 files over 4 MiB skipped |
| Private `SHA256SUMS` | 11/11 OK |

The pre-existing `tests/phase2b/test_builder.py` legacy fixture expects a
`/configs` tree that is absent from this WSL checkout. It was not used as an
RC6 regression gate; the routing-proxy and all Phase 3 tests above are the
applicable offline gates.

## 6. Reproduce the offline build

In WSL, from the repository root, using new work directory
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

Then verify `artifacts/phase3c/private/rc6/SHA256SUMS` with
`sha256sum -c SHA256SUMS`. The build uses no device, USB or block device.

## 7. Physical gates still open

1. Back up/verify the target device, then obtain explicit owner approval to
   install the RC6 SWU (full or minimal-write) on a separate/approved device.
   Verify boot, slot/env state, health, original UI, printer/bridge BootGuide,
   multi-instance and manual USB update behavior.
2. After reboot and factory reset, re-check the original UI, health,
   `--ota-isolation` service flag, zero-version no-update response, blocked
   online actions, the ThingsBoard redirects and preserved manual USB/factory
   reset.
3. Verify the standalone IMG end-to-end through FEL/PhoenixSuit on a
   separately approved device, including recovery after an interrupted
   install. No FEL entry/burn or device reset has been performed.
4. Do not interrupt power/USB while an approved install is running. The
   working SonicPad and printer MCU have not been touched by this RC6 build.
