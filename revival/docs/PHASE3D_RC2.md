# Phase 3D — SonicPad Revival RC2 hardening report

Start point: `63f7d4cd19b92313b50c8f0af0bff423233b466c` (Phase 3C, branch
`phase2d/native-builder-corrections`). RC2 keeps the original Creality UI,
Qt WebEngine QML shell, vendor Django backend, nginx, printer profiles,
calibration/config directories and OS. It remains an **offline** release:
no physical device, printer, MCU, USB or bootloader was touched in this phase.

## 1. Independent RC1 audit — findings addressed

An independent code/data audit of `63f7d4c` identified the following
high-priority defects; each was fixed in RC2 or is explicitly listed as a
remaining limitation.

| Finding | RC2 resolution |
|---|---|
| Printer-busy guard checked only port 7125, failed open on errors and ignored rollback/restart | New [printer_state.py](../tools/printer_state.py) classifies all four slots using config, enabled service, Moonraker HTTP, Klipper process/UDS and `print_stats.state`. `printing`/`paused` blocks updates/restarts; unreachable, malformed or Klipper-disconnected states are `unknown` and also block. Only proven-unused slots are `unused`; configured-but-dead slots are `failed`, not unused. `--force` never bypasses a confirmed print/pause. |
| Health committed a release with Klipper down or only one instance; any listener passed as proxy | [health_supervisor.py](../tools/phase3_assets/usr/lib/sonicpad/health_supervisor.py) checks every configured/enabled slot (`/server/info` + `/printer/info` + `/printer/objects/list`), exact Klipper/Moonraker versions and config-file path, process-inode/start-time freshness per service, builder identity and the proxy's new authenticated-by-identity `/__sonicpad_health` endpoint. |
| Automatic trial rollback could stop a print; restart errors were suppressed; unused slots restarted | [service_control.py](../tools/service_control.py) serializes operations, refuses while any slot is busy/unknown, stops only enabled services, restarts only enabled/configured slots, waits for ready identity and returns nonzero with per-action details. Trial rollback is **deferred** while any slot is busy or unknown; the trial marker stays and retries later. `restart_runtime.sh` is now a thin `exec` wrapper (no `|| true`). |
| Boot seeded regardless of UDISK mount, free space, or dependency failure | `runtime_boot.sh` waits up to 30 s for a real `/mnt/UDISK` mountpoint from `/proc/mounts`, performs a write probe, requires ≥450,000 KiB free, retries seed/verify up to 3 times, writes atomic `state/runtime-ready`, and services wait ≤60 s for it and `return 1` otherwise. `install_archive` also checks archive size + 32 MiB free. |
| Trial marker could be stale/malformed; timeout reset on supervisor restart; commit did not check marker | Corrupt markers are quarantined; `commit_trial` verifies marker `current` equals active current; trial start is stored as boot-relative `started_uptime`; active-release processes must have started after the trial; stale markers are removed/quarantined on seed/mismatch. |
| Per-instance data shared through one `-d /mnt/UDISK` | Moonraker now runs each slot with its own `-d /mnt/UDISK/.sonicpad_moonraker/slotN`; the file-manager compatibility path maps config/log by the actual config file path/slot, with UDS fallback. Klipper slots 2–4 get unique `-I /tmp/printerN` so multiple Klippers do not collide on `/tmp/printer`. |
| Stock Moonraker init replaced arbitrary user configs when the cfg-version record was missing | Patch only replaces the hard-coded stock-default MD5; user modifications are kept. Existing user configs are migrated section-wise with `moonraker.conf.pre-rc2.bak`. |
| Legacy LMDB history not migrated; no per-instance DB | [legacy_moonraker_migration.py](../tools/legacy_moonraker_migration.py) converts read-only copies to modern SQLite per slot, preserves originals, skips existing targets, checks integrity/counts and logs results. |
| World-writable config dirs, untracked-code trust and unauthenticated builder exposure | Partially addressed only. Rootfs keeps stock-compatible `0777` data directories (documented as a remaining hardening item); release verification still hashes only TRACKED files; direct nginx builder routes are loopback/local-network only in this offline candidate (no TLS/auth). These remain pre-public-release gates, not claimed fixed. |

Not all audit findings are fixed: full-tree verification of every untracked
runtime file, signing/authentication of runtime archives and builder, and
removal of world-writable data directories are acknowledged remaining work
(see §7).

## 2. What changed in RC2

- **Multi-printer safety:** `printer_state.py`, `service_control.py`, updated
  `phase3_runtime_manager.py` (busy check before activate/rollback/recover,
  guarded restart and automatic rollback on failed restart), updated health
  supervisor, per-slot DB/data paths and unique Klipper ptys.
- **Boot/service reliability:** `runtime_boot.sh` mount/writable/space checks,
  bounded retries, atomic readiness marker; all stock Klipper/Moonraker
  services and new services gate on it; `sonicpad-health` has `STOP=0` so it
  stops before printer services; service stop/start verified by actual
  listener/UDS/version identity, not just exit codes.
- **Recovery/update hardening:** disk-space precheck, corrupt/incomplete/
  mismatch/checksum/process-loss tests, trial journal/marker checks, deferred
  rollback during prints. [PHASE3D_ACCEPTANCE_RECOVERY.md](PHASE3D_ACCEPTANCE_RECOVERY.md)
  documents vendor A/B behaviour (no automatic fallback), stock SWU/FEL and a
  single-device physical acceptance procedure with hard stop conditions.
- **Original features:** safe reversible LMDB → SQLite migration preserving
  originals; section-aware Moonraker config migration with backups; stock
  timelapse component retained; configs/logs/gcode/camera/timelapse/network/
  language paths preserved.
- **Original UI:** rebuilt lab QML shell (`sp_shell`) with the updated
  compileConfig bridge and drove the original vendor QML/Fluidd Pad through
  the **real RC2 nginx → Django/routing-proxy/Moonraker/builder** paths.
  Screenshots and flow log: [artifacts/phase3d/ui](../artifacts/phase3d/ui).
- **MCU firmware audit:** all 32 legacy prebuilt assets were identified and
  moved into `legacy-mcu-quarantine` inside the rootfs with a SHA-256 manifest
  ([legacy-mcu-audit.json](../artifacts/phase3d/legacy-mcu-audit.json)); stock
  model selection still installs configs; outdated binaries cannot be
  distributed as current firmware. STM32F042/SAMD21E15 size options are
  documented in §5; no silent feature removal was applied and the verified
  Ender-3 S1 Plus v0.14.0 profile is unchanged.
- **Release:** RC2 SquashFS/SWU/config.ini built from official 54.20, with
  official kernel/U-Boot unchanged and stock-tool validation. Details in §6.

## 3. Validation evidence

### 3.1 Automated tests

`python3 -m unittest discover -s revival/tools -p 'test_phase3*.py'`:
**38 tests passed** on Linux Python 3.14.4 (18.0 s), covering the RC1 tests,
multi-printer state classification incl. dotted init names
(`test_phase3d_printer_state.py`), Moonraker config migration idempotence/
newline handling (`test_phase3d_config.py`), rollback from a damaged trial
release, corrupt release, incomplete extraction and insufficient-space refusal
(`test_phase3c_runtime.py`).

### 3.2 Four simultaneous real Klipper/Moonraker instances

In a disposable RC2 chroot with a separate UDISK tmpfs, four stock Ender-3 S1
Plus configurations were run with real Klipper v0.14.0+c9559fa and Moonraker
v0.11.0+985c1d0 using simulated MCU protocol dictionaries (no printer MCU),
together with the real builder (8070) and routing proxy (8005):

- ports 7125–7128 reported `klippy_state=ready`, `klippy_connected=true`,
  `print_state=standby`, identical expected versions;
- RFC6455 WebSocket handshakes succeeded on all four (`/websocket`);
- builder and proxy identity health passed; no API errors in 4 samples;
- memory per Klipper ~83–84 MB, per Moonraker ~118–120 MB, builder ~66 MB,
  proxy ~60 MB (QEMU/RSS lab values).

Evidence: [rc2-four-instance-short.json](../artifacts/phase3d/rc2-four-instance-short.json).
After the code-review fixes (dotted `klipper_service.2` names were corrected),
the final SquashFS was extracted and a second short lab on that final image
ran two samples with `service_control.verify_all`: **all four configured slots
reported ready/idle with no errors**, builder and proxy identity passed, and
all four WebSocket handshakes succeeded. Evidence:
[rc2-final-image-lab.json](../artifacts/phase3d/rc2-final-image-lab.json).

### 3.3 Extended stability

A 2-hour run (7200 s deadline; 7201 s wall from 04:51:14Z to 06:51:15Z,
240 samples at 30.01 s mean interval, four instances + builder + proxy) was
run on the RC2 runtime code. Results are summarized in
[rc2-stability-summary.json](../artifacts/phase3d/rc2-stability-summary.json)
and the full sampled series in
[rc2-stability-series.csv](../artifacts/phase3d/rc2-stability-series.csv).
It tracks per-slot API/WebSocket success, per-process CPU and RSS, UDISK free/
log growth, and any child exit/restart.

- **239/240 clean samples (99.58%)**, zero child exits/restarts, all four
  WebSockets succeeded in all 240 samples, and Moonraker/Klipper versions and
  ready state stayed constant.
- One isolated Moonraker HTTP timeout occurred on slot 2 at 06:50:15Z; the
  next sample at 06:50:45Z was healthy and every process stayed alive. The
  harness's strict all-samples-clean flag is therefore `false`; the transient
  is retained in the evidence, not hidden.
- Per-instance Moonraker RSS stayed within 62–116 MB (mean ~81 MB) and Klipper
  33–81 MB, builder 22–64 MB (startup peaks included; no monotonic growth for
  the eight Klipper/Moonraker processes). UDISK free fell by ~16.9 MiB and
  printer logs grew from 155,139 to 719,582 bytes.
- **Residual concern:** the routing proxy's RSS rose from 44.3 MB to 124.0 MB
  (maximum 159.7 MB) over the two hours. All its health checks and WebSocket
  probes succeeded; the cause is not yet identified (per-request threading /
  allocator behaviour under QEMU is suspected, not proven). This is listed in
  §7 as a follow-up item, not claimed fixed.

### 3.4 LMDB → SQLite migration

[phase3d_lmdb_test.py](../tools/phase3d_lmdb_test.py) ran under vendor Python
3.7 with the stock `lmdb` module on three fixture instances containing
`history` (3 jobs), `job_history`, `authorized_users`, `gcode_metadata`,
`webcams`, `fluidd` and `moonraker` namespaces:

- all three migrated to separate `slotN/database/moonraker-sql.db` with
  `PRAGMA integrity_check = ok`, expected namespace counts (history 3,
  authorized_users 1, gcode_metadata 1, webcams 1, database 3) and per-slot
  instance IDs;
- source LMDB `data.mdb` hashes were unchanged after migration;
- a second run skipped existing targets and returned success (idempotent);
- absent slot 4 legacy data was reported as skipped, not failed.

Evidence: [legacy-db-migration-test.json](../artifacts/phase3d/legacy-db-migration-test.json).

### 3.5 Original UI integration

Inside an isolated x86 lab container (QtWebEngine + Xvfb), the original vendor
`main.qml`/`sp_shell` and original Fluidd Pad bundle were loaded from the
real RC2 chroot nginx (`http://127.0.0.1:8000`), with real vendor Django
(`:8004`), routing proxy (`:8005`), four real Moonraker instances and the real
builder. The original FirmwareTools page rendered, printer/model selectors
(STMicroelectronics STM32 / STM32F401 / 64KiB bootloader / USART1) selected,
and the RC2 nginx returned the rewritten `get_server_url`
(`http://127.0.0.1`, port 80, `same-origin-local-builder`). Screenshots:
[ui/FirmwareTools default](../artifacts/phase3d/ui/02-firmware-tools-default.png),
[configured](../artifacts/phase3d/ui/03-firmware-tools-configured.png), and
the page after the Generate click.

**Limitation:** the original FirmwareTools `Generate` click requires a local
machine serial (`dn`) and USB status from the vendor UI bridge. The lab shell
is a compatible simulation, not vendor `qt-browser` (which has no offscreen
plugin). Injecting simulated serial/USB state did not produce a compile
request in the lab; the actual Generate/Export HTTP flow through nginx was
verified with the real builder in Phase 3C (STM32F401 `klipper.bin` 36,444 B
and AVR `klipper.elf.hex` 126,185 B, hash-matched). The end-to-end QML button
click on real hardware therefore remains untested, and is listed as a
remaining gap rather than claimed as verified.

### 3.6 MCU firmware audit and size investigation

All **32** prebuilt resources (983,354 bytes, 27 unique payloads; 27 raw
`.bin`, 5 Intel HEX; no `.uf2/.elf/.dfu`; one MKS-XOR `.bin`) were found under
the stock `printer_config/firmware` tree. Embedded Klipper identify data
shows they belong to old lineages (`v0.10.0-169`, `v0.10.0-455`,
`V0.2.2`, `1.3.0.40`), **not** the pinned v0.14.0 host. Six paths are
unreferenced (five duplicates, one orphan); 26 are referenced by the vendor
`PRINTER_LIST`; GD32F303xe and HC32F460 have no current builder profile.
RC2 moves the whole tree (unchanged bytes) to
`/usr/share/klipper-brain/legacy-mcu-quarantine/firmware`, records hashes in
[manifest.json](../artifacts/phase3d/legacy-mcu-audit.json), and leaves the
stock config files and Ender-3 S1 Plus configuration at their original paths.
This is reversible by design, but the files must not be represented as
v0.14.0 output.

Size investigation (no new silent feature cuts applied): the pinned builder
already uses `-Os`, sections, `--gc-sections`, LTO and whole-program for the
small targets. Remaining overflows are STM32F042 (5,202 B, 8 KiB bootloader +
USART1) and SAMD21E15 (7,174 B, no bootloader + USB). Realistic options:
explicit reduced-feature v0.14.0 profiles using Klipper's optional-feature
Kconfig (visible capability manifest, no generic defaults changed); a second
pinned older MCU source only with an explicit host/MCU pairing (not
implemented); or a "no bootloader" layout change only if the real board is
approved for it (not applicable to SAMD21E15). No optimization experiment was
committed as a default in RC2; both profiles still fail explicitly with no
output. The verified Ender-3 S1 Plus F401 profile/board pin is unchanged.

### 3.7 Boot, seed and recovery rehearsal

- Fresh RC2 chroot with **separate tmpfs-mounted UDISK** (not a rootfs
  directory) ran `runtime_boot.sh` end-to-end: mount/writable/space checks,
  seed extraction, manifest verification, config migration, LMDB migration
  (absent → skipped), atomic `runtime-ready`, `current=rc2`, boot_rc=0.
- A missing/unmounted UDISK makes `runtime_boot.sh` exit without creating
  `/mnt/UDISK/sonicpad`; low-space refusal and release archive checks are
  covered by tests (`insufficient space`, incomplete extraction, tampered
  file, checksum mismatch).
- SquashFS `unsquashfs` extraction, service-script syntax and stock nginx/boot
  script presence are verified after the final build.
- No physical procd PID-1 boot, respawn or shutdown was available in the WSL
  chroot. Real `procd` service management (as opposed to init-script/command
  rehearsals and service_control verification) remains a physical acceptance
  item. `DEPEND=fstab` gates and runtime-ready waits are in the installed init
  scripts. **This is a known limitation of the offline rehearsal.**

### 3.8 SWU / config.ini validation

Final RC2 SWU is `t800-sonic_lcd-ab_1.0.6.54.22.swu` with config.ini generated
by stock `plugins.secret.Encrypt().encrypt_oracle` and round-trip checked. The
stock `swupdate v2019.11.0 --check` reports success and verifies
`sw-description`, kernel, rootfs, U-Boot and `cpio_item_md5`. Manifest:
[rc2-swu-manifest.json](../artifacts/phase3d/rc2-swu-manifest.json); rootfs
manifest: [rc2-rootfs-manifest.json](../artifacts/phase3d/rc2-rootfs-manifest.json).
Kernel and U-Boot hashes are unchanged from official 54.20.

A final-image leakage scan ([release-scan.json](../artifacts/phase3d/release-scan.json))
walked 21,704 regular files (21,659 content-scanned, 45 larger than 4 MiB
skipped by design) for workspace/build paths, host machine names, lab fixture
serial strings, token patterns and private-key headers: **0 unresolved hits**.
Five stock vendor library files contain generic PEM header constants (known
benign, listed transparently). Raw base64 strings were not treated as
credentials; no entropy classifier was run.

The final SquashFS was extracted with `unsquashfs` and a fresh chroot with a
separate tmpfs `/mnt/UDISK` was boot-seeded: `unsquash_rc=0`, `boot_rc=0`,
`current`=rc2, manifest verify OK, service readiness marker and state logs
present, dotted init names/`-I /tmp/printer4`/per-slot Moonraker data path and
legacy quarantine (32 assets) confirmed. Evidence log is kept privately with
the RC2 artifacts (only sanitized summary files are committed).

## 4. Differences from official 54.20 and RC1

| Area | Official 54.20 | RC1 | RC2 |
|---|---|---|---|
| Runtime | vendor Klipper/Moonraker Python envs in `/usr/share` | C3 runtime seed in `/rom`, versioned releases, trial rollback | same + multi-instance safety, deferred rollback, per-slot DB/data/UDS/ptys |
| Services | stock init scripts at S55 | retargeted runtime env + 4 new procd services | readiness gating, bounded retries, health-stop ordering, verify identity, `STOP=0` health |
| Moonraker config | stock defaults (Fluidd updater, OpenWrt updater) | default configs cleaned; user configs untouched | plus section-aware backed-up migration of user configs; no arbitrary replacement on missing version record |
| Moonraker storage | stock LMDB `.moonraker_database*` | shared `-d /mnt/UDISK` | per-slot SQLite dirs with read-only-copy LMDB migration, originals preserved |
| CORS | missing `CXSW-OS-LANG` | patched allow-list | unchanged |
| MCU prebuilt | stock legacy `firmware/` tree | present unchanged | moved to `legacy-mcu-quarantine` with manifest; config selection preserved |
| Runtime versioning | n/a | rc1 seed | rc2 seed; rootfs `/etc/sonicpad-release` `1.0.6.54.22-rc2` |
| SquashFS | 410.8 MB | 489,566,208 B, 47,304,704 B headroom | see §6 sizes |
| Physical recovery | vendor A/B + FEL | documented offline | documented with prerequisites/stop conditions; no bootloader change |

## 5. Original feature preservation matrix

| Feature | Status | Evidence / limitation |
|---|---|---|
| Fluidd Pad web UI via original nginx | Verified offline (real UI lab) | QML/WebEngine loaded original frontend from real RC2 nginx; screenshots |
| Qt browser/QML shell | Lab-compatible shell verified; vendor `qt-browser` untested | actual vendor binary has no offscreen plugin; original files preserved |
| FirmwareTools model selectors | Verified offline | STM32F401 options selected via CDP in original frontend |
| Generate button end-to-end in real UI | Partially verified / degraded in lab | real backend + rebuilt shell; click did not produce compile request due to lab bridge/USB/serial state; real builder API flow verified in RC1 lab |
| Django backend | Verified offline | real vendor env served `get_server_url`, `get_current_printer`, model list; hardware-dependent endpoints error without hardware |
| Klipper (four instances) | Verified with simulated MCU dictionaries | four ready in real lab |
| Moonraker (four instances) | Verified offline | ports 7125–7128, WS handshake OK; versions v0.11.0+985c1d0 |
| Printer configs/calibration/thumbnails/G-code | Preserved | files untouched; G-code/metadata namespace migration verified |
| LMDB history/auth/webcams metadata | Migrated with originals preserved | 3 slots fixture; actual device data untested |
| Moonraker config warnings | Addressed with backups | migration test + fresh default patched; user config values preserved except listed warning options |
| Timelapse component | Loads under modern Moonraker | camera/ffmpeg hardware rendering untested |
| Multi-printer 2–4 | Verified offline (four-instance lab) | per-slot data/UDS/ptys |
| Camera/webcam/network/Wi-Fi/language/factory reset | Preserved; hardware/UX untested | vendor service/script/config paths; no physical validation |
| Legacy prebuilt MCU firmware | Quarantined (reversible) | 32 assets manifest; stock config installs remain |
| STM32F042/SAMD21E15 | Still unsupported (explicit build failure) | size options documented, no silent feature removal |
| Runtime update/rollback | Verified offline | multi-printer guard, deferred rollback, stale marker quarantine, real rc1↔rc2 trials |
| Firmware boot recovery | Untested physically | stock A/B + FEL documented; no auto-fallback |
| procd PID-1 startup/respawn/shutdown | Not verified offline | init-script/command rehearsal only; physical gate |
| USB SWU/config.ini | Stock-tool validated offline | no physical USB install |

## 5b. Reproduce RC2 (no device access)

From a trusted Linux checkout with Python 3.12, the private C3 runtime archive,
the real builder tree and the official 1.0.6.54.20 rootfs/SWU extraction:

```sh
# 1) unit tests for release, services, multi-printer state, config migration
python3 -m unittest discover -s revival/tools -p 'test_phase3*.py' -v

# 2) stage + pack the real runtime seed, build rootfs+SquashFS, build SWU
python3 revival/tools/phase3_build_rc2.py \
  --runtime /path/to/runtime-bundle-c3.tar.gz \
  --official-rootfs /path/to/official-1.0.6.54.20 \
  --official-swu-dir /path/to/extract-1.0.6.54.20/swu \
  --work /root/phase3d-build/rebuild --version rc2 \
  --rootfs-version 1.0.6.54.22-rc2 --swu-version 1.0.6.54.22
```

(The wrapper calls `phase3_build_rc1.py`, whose defaults were updated to RC2;
individual commands are the same as in [PHASE3C_RC1.md](PHASE3C_RC1.md).)

For the four-instance lab, copy the final rootfs into a disposable chroot with
`/proc`, `/dev/pts`, `/sys` and a **separate tmpfs mounted at `/mnt/UDISK`**,
run `/usr/lib/sonicpad/runtime_boot.sh`, then:

```sh
chroot /root/phase3d-build/test-boot \
  /mnt/UDISK/sonicpad/current/python/bin/python3.12 \
  /opt/phase3d/revival/tools/phase3d_lab.py \
  --work /tmp/phase3d-lab --duration 7200 --interval 30 \
  --result /tmp/phase3d-stability.json
python3 revival/tools/phase3d_summarize_stability.py \
  /tmp/phase3d-stability.json \
  revival/artifacts/phase3d/rc2-stability-summary.json \
  revival/artifacts/phase3d/rc2-stability-series.csv
```

Vendor-Python LMDB migration test (inside the RC2 chroot):

```sh
chroot /root/phase3d-build/test-boot /usr/bin/python3.7 \
  /opt/phase3d/revival/tools/phase3d_lmdb_test.py --work /tmp/lmdb-test
```

## 6. RC2 artifacts (private; not committed)

All RC2 artifacts are under
`H:\Ai projects\SonicPad\artifacts\phase3c\private\rc2\` on the build machine.

| Artifact | Bytes | SHA-256 / identifiers |
|---|---:|---|
| `rc2.sqsh` (rootfs SquashFS) | 489,586,688 | `7b266262e91cd4479671509ced3d0fbd24dc8d3a60d6af0095bcdaa16b99b49a` |
| `release-rc2.tar.gz` (runtime seed) | 102,866,756 | `b92ee7b893bab2375e5383c7ad4696eee6c9e09c939b4e2cf46e0e949f2dd6f5` |
| `t800-sonic_lcd-ab_1.0.6.54.22.swu` | 501,576,192 | SHA-256 `1469a67e0ffe8c624b9b59bbbbc65670e5abe885e22539c352183ed6644dc4c9`; MD5 `a8cf107f9ea5d5d316b05b8c1849e1ff` |
| `config.ini` | 195 | SHA-256 `655bea55f403042ae4901b0f57ff5246016a704e26367616b7a7df423ef20de5` |
| `rc2-rootfs-manifest.json` | 4,193 | rootfs patches, key file hashes, quarantine summary |
| `rc2-swu-manifest.json` | 3,130 | stock `swupdate --check` result, metadata |

RC2 SquashFS: **466.91 MiB of 512 MiB**, **47,284,224 B (45.09 MiB) headroom**.
`config.ini` decrypts with the stock Creality secret plugin to
`{"file":"t800-sonic_lcd-ab_1.0.6.54.22.swu","hash":"a8cf107f9ea5d5d316b05b8c1849e1ff","type":"whole_machine","version":20261222071841}`.
Kernel and U-Boot are unchanged from official 54.20: kernel 10,969,088 B
`f2c44754…54f9`; U-Boot 1,015,808 B `75cafea0…4b8e`. The SWU description
reports `Version 1.0.6.54.22` and `SonicPad Revival RC2 firmware update (base
1.0.6.54.20)`; stock `swupdate v2019.11.0 --check` prints
`successfully checked` and verifies the cpio CRC/MD5 manifest. RC1 artifacts
remain untouched under `.../private/rc1/`.

Sanitized evidence: [artifacts/phase3d/README.md](../artifacts/phase3d/README.md)
(including [release-scan.json](../artifacts/phase3d/release-scan.json) and
[rc2-stability-summary.json](../artifacts/phase3d/rc2-stability-summary.json)).

## 7. Remaining limitations / pre-public gates

1. Physical A/B boot, USB/SWU installation, procd PID-1 startup/respawn/
   shutdown and real MCU/printer operation remain unvalidated.
2. Full runtime release tree authentication (signature) and hashing of every
   untracked file are not implemented; TRACKED set is the RC1 trust model.
3. Builder nginx routes lack user authentication/TLS; this is an offline local
   network RC. World-writable stock data directories remain for Creality
   compatibility (hardening deferred).
4. Original vendor `qt-browser` click-through remains untested; lab shell is
   a compatible substitute. UI Generate click with real backend is not proven
   (see §3.5) although the real builder API path was independently validated.
5. Real LMDB history content, multi-instance mappings on an existing device,
   and config migration on real user configs are untested; migration result for
   live data must be checked via the logs/backups first.
6. MCU size optimization for the two failing profiles is not implemented; no
   silent feature removal. GD32F303/HC32F460 legacy assets have no v0.14
   builder profile.
7. X11/Wayland Qt shell, camera/ffmpeg timelapse, network/Wi-Fi and cloud
   functions require hardware validation.
8. The stock firmware boot path has no automatic fallback; the acceptance
   procedure relies on a preserved official 54.20 slot and verified FEL/UART
   recovery prerequisites.
9. The routing proxy showed unexplained RSS growth (44.3 → 124.0 MB, peak
   159.7 MB) over the 2-hour lab run while remaining functionally healthy.
   Needs profiling/fix before long-duration production claims. The 2-hour run
   also had one isolated Moonraker timeout on slot 2 (239/240 clean).
10. A chroot attempt to supervise a real service with stock `ubusd`/`procd`
    did not produce a ubus socket under qemu-user; it was not counted as a
    successful procd rehearsal. Procd PID-1 startup/respawn/shutdown remains a
    physical-device acceptance item.
11. After the code review discovered the dotted init-name bug
    (`klipper_service.2`), the corrected code was unit-tested (38 tests), the
    final image was rebuilt, and a short final-image lab (two samples) ran
    `service_control.verify_all` successfully for all four slots. The 2-hour
    stability run used the pre-fix lab harness (that harness did not call
    `service_enabled`); its runtime result remains valid, but it was not
    repeated for another 2 hours on the final image.

## 8. RC2 readiness verdict

**Offline RC2 hardening pass; physical-test readiness is CONDITIONAL GO only
under the documented acceptance gates.** The four-instance real lab, LMDB
migration, MCU quarantine, config migration, service safety, SWU/config stock
validation and the 2-hour stability run support an offline RC2 candidate.
No physical deployment or public firmware release is authorised. Before any
write to the reference device, complete every prerequisite in
[PHASE3D_ACCEPTANCE_RECOVERY.md](PHASE3D_ACCEPTANCE_RECOVERY.md), including a
confirmed FEL/UART recovery path and a preserved official stock slot.
