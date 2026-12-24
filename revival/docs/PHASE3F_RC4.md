# Phase 3F — BootGuide restoration, MCU optimization and RC4

**Date:** 2026-12-24  
**Branch:** `phase2d/native-builder-corrections`  
**Baseline:** RC3 (`3d04a58b2a4f3cf1f62e20a0cf7fae519dd513a6`) plus the plan commit
`b90a65e`  
**Scope:** offline engineering and disposable-lab validation only. No physical
SonicPad, printer, MCU, USB stick, printer command or bootloader was touched.
The reference device remains untouched.

## 0. Audit, incident root cause and preservation

The previous session's NUL failure was **not** caused by the BootGuide catalog.
The catalog is clean strict UTF-8 with **0 NUL bytes** and 50 valid entries
(SHA-256 `bb12ec5b7f0d4398b260d7d83b5a79d8bb11b58f229513bafe82eafef5fcab3d`).
The failing tool result in the earlier session was the raw output of
`wsl -l -v`/WSL diagnostics: `wsl.exe` emitted UTF-16LE text with interleaved
NULs (for example `\x00 \x00N\x00A\x00M\x00E`), which was injected into the
next prompt and caused the API 400. The same class of WSL startup failure
(`Wsa/Service/WSAETIMEDOUT`) recurred during this session and was safely
contained by a Python wrapper that captures bytes, decodes defensively, strips
NUL/control characters and returns bounded ASCII JSON. A second WSL hang
required a `wsl --shutdown` restart; no project files or in-progress builds were
lost.

The working tree was never reset or cleaned. The prior unfinished Phase 3F
changes (builder guards, rootfs integration, tests and 9/12 compiled BootGuide
targets) were preserved. The three remaining targets (HC32F460 and both AVR
profiles) were built from the already staged source/toolchain, and all 12
targets were re-verified/reused. No completed build was restarted from scratch.

## 1. Verdict

**CONDITIONAL GO for physical acceptance of the full RC4 SWU; NO-GO for public
release or a claim of universal printer support until the physical gates
pass.**

| Area | RC4 result |
|---|---|
| BootGuide restoration | 50-model catalog and build manifest generated. 37/40 card models use generated assets; 3 card models fail closed explicitly. 10/10 line-write models use generated assets (7 serial variants). 50/50 config templates remain on stock paths. |
| Runtime guard | `/files` copy requests are intercepted for BootGuide firmware paths; only manifest-listed generated assets are allowed; actual bytes on the USB export are SHA-256/size verified before success. Quarantine is rejected. All nginx `/files` locations (ports 80, 8000 and 8819) route through proxy 8005. |
| Direct flash | `line_write_printer` is disabled unless the vendor flash upstream is configured; it forwards only manifest-listed files whose on-disk size and SHA-256 match. The original vendor implementation still performs any physical write. |
| Small-flash MCU | STM32F042 and SAMD21E15 are **not BootGuide boards**. Upstream-style limited-code-size candidates fit (22,992 B / 24,204 B), but generic profiles remain full-featured and fail closed; no silent feature removal. |
| Offline tests | 74 Phase 3 tests + 14 routing-proxy tests pass. |
| 50-model acceptance matrix | **PASS**: 0 failures; 37 card copies simulated and actual-byte verified; 50/50 config paths checked; 10 direct-flash assets hash-checked; 3 blocked rows fail closed. |
| RC4 build | SquashFS 490,381,312 B (44.34 MiB headroom); full and minimal SWUs stock-checked; boot-seed passes; final extracted image four-instance lab 16/16 samples clean. |
| Leakage scan | **PASS**: 0 unresolved hits across 21,679 scanned regular files. |
| Physical acceptance | Prepared in [PHASE3F_ACCEPTANCE_RECOVERY.md](PHASE3F_ACCEPTANCE_RECOVERY.md); **not executed**. Original-UI click-through of the new BootGuide guard also remains a gate. |

## 2. BootGuide implementation

### 2.1 Catalog and generated assets

The sanitized catalog is
[bootguide-catalog.json](../artifacts/phase3f/bootguide-catalog.json) (50 rows,
5 groups: Ender 27, CR 18, Flsun 2, Prusa 2, Sermoon 1). The generation
pipeline is [phase3f_bootguide_pipeline.py](../tools/phase3f_bootguide_pipeline.py).
It builds 12 unique pinned-Klipper v0.14.0 targets with the vendor ARM/AVR
toolchains, verifies every build output against its build manifest, and emits
18 generated files (three of them are members of the 2 directory assets):

- card/USB files: 15 direct files plus the Q5 (`Robin_nano.bin`,
  `Robin_nano35.bin`) and SR (`Robin_nano_v3.bin`) directory members;
- direct-flash files: 10 USB line-write inputs and 7 serial line-write inputs;
- no legacy prebuilt image or quarantine path is copied.

`Q5-klipper/Robin_nano.bin` uses the pinned Klipper `update_mks_robin.py` XOR
transform; the transform self-test and output hash are recorded in the
manifest. All other assets are copied from verified build outputs. The
generated manifest is
[bootguide-manifest.json](../artifacts/phase3f/bootguide-manifest.json); its
installed copy hash is
`d83b9d0c9501288edfd124c33f27e23fbae9433169af196b2691124e39e1029d`.
Host/private work paths (`output_dir`) are excluded from the installed/public
manifest.

### 2.2 Model status and fail-closed rows

| Status | Count | Meaning |
|---|---:|---|
| `restored_offline` | 11 | Generated card/line asset; normal card row has USB + serial variants where applicable |
| `restored_offline_conditional` | 4 | Generated but conditional (HC32 Ender-2 Pro; shared GD32-safe F103; Ender-5 S1 serial wiring note) |
| `restored_offline_conditional_mks_only` | 1 | Flsun SR: MKS Robin Nano V3 asset only; early SKR `firmware.bin` intentionally not generated |
| `restored_offline_usb_only` | 21 | Generated USB card asset; serial variant blocked because the vendor path/interface is not proven for that model |
| `restored_offline_direct_flash` | 10 | Generated direct-flash (USB, plus 7 serial) assets; forwarded to original vendor implementation after verification |
| `blocked_unsupported` | 3 | Explicitly blocked; no generated asset; no stale fallback |

The three blocked rows are:

- **CR-10 Smart STM32F103 V2.5.S1 (id 32)** and **CR-10 Smart Pro STM32F103
  V2.5.S1 (id 35)**: pinned Klipper v0.14.0 `MACH_STM32F103` declares 64 KiB
  `FLASH_SIZE`; a 64 KiB bootloader leaves zero application bytes. No valid
  v0.14 F103 64 KiB image exists without changing pinned source.
- **Ender-3 V3 SE GD32F303RET6 (id 20)**: no pinned Klipper v0.14 target or
  proven board profile; legacy binary stays quarantined.

Other important conditions are recorded per row in the manifest: CR-10
Smart/Pro F401 use the shared 64 KiB F401 build with PA0 high (Pro requires
it); Ender-2 Pro HC32 uses 168 MHz / 0x8000 application base (Kconfig default
and vendor vector evidence, physical validation required); Flsun Q5 contains
both F103 MKS-XOR and F407 community-evidence variants and requires board
revision confirmation; Ender-5 S1 direct-serial wiring is not documented, so
USB is the supported default.

### 2.3 Runtime copy guard and direct-flash guard

The original vendor Django backend still performs file copies and any physical
write. RC4 adds:

- [routing_proxy.py](../mcu_builder/routing_proxy.py):
  `bootguide_guard_decision()` rejects quarantine paths and non-manifest
  firmware paths before contacting the vendor; `verify_bootguide_copy()`
  snapshots the export root before the call and verifies that expected
  generated bytes (size + SHA-256) actually appeared after a vendor success.
  A reported success without verified bytes becomes explicit error code
  `1005`, not success. Directory assets require all expected members.
- [service.py](../mcu_builder/service.py): `_handle_line_write()` refuses to
  forward unless `MCU_BUILDER_VENDOR_FLASH_UPSTREAM` is configured and the
  exact path is a manifest-listed regular file whose size and SHA-256 match.
  It then forwards the original request to the vendor
  `/settings/printer/bin/`; this service never flashes hardware itself.
- [phase3_rootfs.py](../tools/phase3_rootfs.py): every nginx `/files` location
  (all server blocks, including Mainsail on 8819) is routed to proxy 8005;
  `/settings` on the stock UI ports remains on the guard proxy; builder
  locations retain loopback-only ACLs. The builder and routing-proxy init
  scripts receive the BootGuide manifest path; the builder also receives the
  vendor flash upstream URL.

The offline tests cover: blocked/missing/quarantine/unknown firmware,
successful actual-byte verification, false success refusal, target traversal,
config install pass-through, direct-flash disabled mode, blocked manifest
asset, tampered asset refusal, and successful forwarding.

### 2.4 Related fixes

- HC32F460 builder profile added (`mcu_builder/profiles.py`) from pinned
  `src/hc32f460/Kconfig` and stock/upstream Ender-2 Pro evidence; the
  `build_all_profiles` harness selects its explicit config.
- `mcu_builder/core.py` now treats Kconfig's
  `# CONFIG_X is not set` entries as explicit `n` during request validation,
  so deliberate optional-feature disables are not misreported as dropped keys.
- Native-builder pins were updated for the changed builder modules
  (`profiles.py`, `routing_proxy.py`, `service.py`, `core.py`).

## 3. 50-model acceptance evidence

[bootguide-acceptance.json](../artifacts/phase3f/bootguide-acceptance.json) and
[PHASE3F_BOOTGUIDE_MATRIX.md](PHASE3F_BOOTGUIDE_MATRIX.md) were generated
against the extracted final RC4 rootfs:

- 50/50 model rows present; status counts sum to 50;
- 50/50 stock config template paths present;
- 37/37 generated card copies simulated into a disposable export root and
  verified by the same runtime guard (actual bytes, not merely status);
- 10/10 direct-flash generated assets present and hash-verified; runtime
  forwarding/tamper refusal covered by tests;
- 3/3 blocked rows rejected before vendor copy/direct flash;
- 0 failures.

Original-UI click-through and physical USB/printer writes are explicitly
`not_run`; this matrix is offline acceptance evidence, not a physical claim.

## 4. Small-flash optimization summary

Detailed report: [PHASE3F_MCU_OPTIMIZATION.md](PHASE3F_MCU_OPTIMIZATION.md);
evidence: [small-flash-audit.json](../artifacts/phase3f/small-flash-audit.json).

| Profile | BootGuide board? | Baseline | Upstream limited-code-size candidate | Budget / headroom | Decision |
|---|---|---|---|---|---|
| STM32F042 | No | link fails, 5,206 B overflow | 22,992 B image, 22,940 B `.text`, RAM 1,192 / 6,144 B | 24,576 B flash; 1,584 B headroom | Full-featured default stays fail-closed; no silent reduction |
| SAMD21E15 | No | link fails, 7,174 B overflow | 24,204 B image, 24,020 B `.text`, RAM 1,452 / 4,096 B | 32,768 B flash; 8,564 B headroom | Full-featured default stays fail-closed; no silent reduction |

The candidate mirrors the nine `CONFIG_WANT_*=n` options from pinned
`test/configs/stm32f042.config`; it preserves core motion/endstop/ADC/SPI/I2C/
PWM/TMC UART/buttons/LCD/sensors and uses the same vendor GCC 6.3.1 +
`-Os` path. Diagnostic oversized-region ELFs and linker maps were used only for
per-symbol comparison; they are not flashable and are kept as private maps
with hashes in the evidence.

## 5. RC4 packaging and offline validation

### 5.1 Artifacts

Private copies and `SHA256SUMS` live under
`H:\Ai projects\SonicPad\artifacts\phase3c\private\rc4\`; they are outside Git.

| Artifact | Bytes | SHA-256 / MD5 |
|---|---:|---|
| `rc4.sqsh` | 490,381,312 | SHA-256 `08dc93d54247194cc46d04753eda579b8138e1d29bcc5e7f7a6c1d280790d615`; 46,489,600 B (44.34 MiB) headroom |
| `release-rc4.tar.gz` | 103,280,231 | SHA-256 `b466ab9ce58bfdcdcde18b2cdec48c069723150846ce8264660a53d6b968aa97` |
| full `t800-sonic_lcd-ab_1.0.6.54.24.swu` | 502,370,816 | SHA-256 `0254e201fcbe4bdee0a04af15c5fbb3da783ea7404f76d6c9a8355bf4495d716`; MD5 `bfd25b281a9cd8c1f53a92ebb119ad7b` |
| full `config.ini` | 195 | SHA-256 `cf8cc222fa075760046f2665b6e39fdabae079ee0e836f62f0195fbb973bdd12`; metadata version `20261224024531` |
| minimal `t800-sonic_lcd-ab_1.0.6.54.24.swu` | 501,354,496 | SHA-256 `31b9cc4b218dc2802ddb1943ec51f8f64860522fe8c4f744091224108e431732`; MD5 `7911c93a40049d7722d3bf23ee7fcc98` |
| minimal `config.ini` | 195 | SHA-256 `e5f0bdc8126ba4388d2739b0a7cb4bfe0f427163f06c7b911822a4a02321c0bc`; metadata version `20261224024557` |

Both SWUs passed stock `swupdate v2019.11.0 --check` (`successfully checked`).
The full SWU retains the official kernel/U-Boot and A/B bootenv; the minimal
candidate omits only the `awuboot` image and remains conditional on an official
54.20 bootloader. `config.ini` was generated and round-tripped through the stock
Creality plugin. Schema labels are `sonicpad-phase3f-swu/1` and
`sonicpad-phase3f-swu-minimal/1`.

Build reproducer: [phase3_build_rc4.py](../tools/phase3_build_rc4.py).
Rootfs install supports `--bootguide-assets`; the build quarantines the 32
legacy assets first, then installs/verifies the 18 generated files and 2
directory records plus the sanitized manifest.

### 5.2 Validation performed

- **Unit/proxy tests:** 74 Phase 3 tests + 14 routing-proxy tests, all pass.
- **Final extraction:** 21,703 files / 3,862 dirs / 916 symlinks / 21 hardlinks
  from the final RC4 SquashFS.
- **Release/quarantine/assets:** `/etc/sonicpad-release` =
  `rootfs=1.0.6.54.24-rc4`, `runtime=rc4`, `base=1.0.6.54.20`; 32 legacy
  files in quarantine; 18 generated files at the stock firmware path;
  3/3 `/files` locations proxy to 8005; nginx syntax `ok`/`test is successful`
  in the disposable extraction after creating the stock `/var` symlink targets.
- **Boot seed:** `runtime_boot.sh` rc 0; release extracted and verified;
  config/SQLite migrations; `current -> releases/rc4`; all data dirs
  root-owned `0755`.
- **Final-image four-instance lab:** 16/16 samples, 0 API errors, 64/64
  WebSocket checks, all Klipper/Moonraker/builder/proxy children alive,
  proxy RSS constant at 65,392,640 B in every sample (first=last=min=max).
  `service_control.verify_all` was not importable in this disposable chroot
  (harness omission, same as RC3); equivalent `/server/info` + `print_stats` +
  WebSocket checks passed.
- **Leakage scan:** 21,679 files scanned (45 >4 MiB skipped), 0 unresolved
  hits in workspace/host/token/fixture/private-key categories; only five known
  stock cryptography/Qt/glib/gnutls PEM-header occurrences.

Evidence:
[rc4-release-summary.json](../artifacts/phase3f/rc4-release-summary.json),
[rc4-rootfs-manifest.json](../artifacts/phase3f/rc4-rootfs-manifest.json),
[rc4-swu-manifest.json](../artifacts/phase3f/rc4-swu-manifest.json),
[rc4-swu-minimal-manifest.json](../artifacts/phase3f/rc4-swu-minimal-manifest.json),
[rc4-final-image-lab.json](../artifacts/phase3f/rc4-final-image-lab.json),
[rc4-release-scan.json](../artifacts/phase3f/rc4-release-scan.json),
[rc4-rootfs-check.json](../artifacts/phase3f/rc4-rootfs-check.json).

## 6. Remaining limitations and gates

1. **No physical execution:** no A/B boot, USB/SWU install, procd PID-1
   startup/respawn/shutdown, physical MCU flash or printer motion/heat test,
   vendor `qt-browser` click-through or USB write. These remain gates in
   [PHASE3F_ACCEPTANCE_RECOVERY.md](PHASE3F_ACCEPTANCE_RECOVERY.md).
2. **BootGuide original-UI click-through:** the guard and 50-row matrix are
   verified offline; the original Qt/WebEngine UI has not yet clicked through
   the generated-asset copy and direct-flash branches on physical hardware.
   Do not describe those workflows as physically validated.
3. **Unsupported/conditional printer rows:** 3/50 models are blocked; 21 rows
   are USB-only because the serial variant is not proven; 5 rows carry explicit
   conditional evidence notes (HC32, GD32-safe F103, Ender-5 S1 serial, Flsun
   Q5/SR). Review the matrix before flashing any printer MCU.
4. **Small-flash candidates are not enabled:** STM32F042/SAMD21E15 are generic
   profiles; the audit's upstream-style reduction fits statically but lacks
   board wiring/thermal validation. The generic profiles remain fail-closed.
5. **Minimal-write SWU remains conditional:** stock-check only; no physical
   validation. Full vendor-descriptor SWU is the default first acceptance and
   fallback.
6. **Lab/guest environment:** WSL startup/diagnostic output is UTF-16LE in some
   failure modes and was sanitized by the wrapper; WSL had transient
   `WSAETIMEDOUT`/memory-pressure behavior and was restarted once without
   losing work. These host issues are not device defects.
7. **Full-tree integrity is tamper-evidence, not a signature**; root-level
   attackers can rewrite manifest and tree. Archive SHA-256 remains the
   external anchor.

## 7. Recommended next action

Use the full RC4 SWU only through the gates in
[PHASE3F_ACCEPTANCE_RECOVERY.md](PHASE3F_ACCEPTANCE_RECOVERY.md), after
recording the current device state, confirming FEL/UART recovery and freezing
the official 54.20 stock slot. Start with Ender-3 S1 Plus model selection,
config install, and generated card-copy byte verification; keep the legacy
BootGuide paths and line-write physical tests out of the initial smoke unless
separately authorised. Do not publish or claim universal support from this
offline report.
