# Phase 3E — SonicPad Revival RC3 final pre-flash engineering

**Date:** 2026-12-23  
**Branch:** `phase2d/native-builder-corrections`  
**Resume baseline:** `a5607330a582aa5bdd4f4d3a3e2577cfb3f0ce97` (Phase 3D RC2)
**Scope:** offline engineering and disposable-lab validation only. No physical
SonicPad, printer, MCU, USB stick, printer command or bootloader was touched.
The reference device remains untouched.

## 0. Fresh-session audit and preservation

- I did not import the previous session's conversation. The fresh session
  started with a clean working tree at `a560733…`; no uncommitted or untracked
  Phase 3E work existed to recover. Existing Phase 3E artifacts were **not**
  found; the preserved RC2 and RC1 artifacts were retained and built upon.
- The working tree was never reset or cleaned. `git status` was inspected
  first; the only running project-specific processes found at the start were
  an unrelated long-running WSL process from another project and normal host
  services. No project job was running.
- Phase 3E used disposable WSL/chroot roots and private lab directories
  outside git. Private raw binaries remain out of the repository. All evidence
  committed here is sanitized text/JSON/PNG; command output was bounded and
  control characters stripped.
- One late WSL memory-pressure incident caused the Ubuntu distro to become
  unresponsive during an RC3 build and a lab attempt. The distro was restarted
  (files preserved on disk); the build was retried with bounded mksquashfs
  memory/parallelism. No RC1/RC2 artifact or backup was modified. The build
  incident is itself consistent with the host-pressure finding in §3.3.

## 1. Verdict

**RC3 is built and offline-validated; physical acceptance remains a
CONDITIONAL GO under the gates in
[PHASE3E_ACCEPTANCE_RECOVERY.md](PHASE3E_ACCEPTANCE_RECOVERY.md).** No public
firmware release or physical flash is authorised by this report.

| Area | RC3 result |
|---|---|
| Original UI Generate → Export | **PASS in the isolated original-UI lab**: original FirmwareTools click drove real `compileConfig` → real local builder → export dialog → USB export; exported file hash equals builder manifest. QEMU latency required extra original `searchResult()` polls (recorded); vendor `qt-browser` remains a physical gate. |
| Routing proxy RSS growth | **Resolved in target-runtime benchmark and 24-sample final-image lab**: thread-per-request replaced by fixed worker pool + bounded queue; old grew +63 MB over 1500 requests, RC3 stayed flat (58.0 MB in lab; 47.7 MB plateau over 3000 requests). |
| Isolated Moonraker timeout | **Investigated**: single 3 s client timeout under WSL2 memory-pressure/page-allocation stalls; all processes alive, next sample clean, all WebSockets passed. Not a persistent Moonraker defect; no production Moonraker change. |
| Minimal-write SWU | **Evaluated and built**: stock `swupdate --check` passes with both `awuboot` entries removed, kernel/rootfs + all bootenv retained. **CONDITIONAL**; full vendor-descriptor SWU remains default for first physical acceptance. |
| Legacy MCU quarantine impact | **Verified**: model list/config install/FirmwareTools preserved; 40/50 BootGuide card models have broken silent firmware copy and 10/50 line-write models lack firmware inputs. Keep quarantine; document; do not use BootGuide firmware paths. Quarantine is not an authorization boundary (`copy_file` can still copy a supplied quarantine path). |
| Runtime integrity / access / permissions | **Improved**: full-tree release manifest (`sonicpad-phase3e-full/1`), builder routes loopback-only with 256k body limit, runtime-created data dirs 0755 root-owned, 63 Phase 3 tests + 8 proxy tests pass. |
| Real legacy migration validation | **PASS on disposable copies**: real configs + real stock SQLite migrated; no real LMDB exists (honest N/A). Fixed broad update_manager strip; added real SQLite→slot1 migration. |
| RC3 build | **PASS offline**: SquashFS 490,008,576 B (44.69 MiB headroom), full + minimal SWUs stock-checked, boot-seed and four-instance final-image lab pass. |
| Physical acceptance | Prepared in [PHASE3E_ACCEPTANCE_RECOVERY.md](PHASE3E_ACCEPTANCE_RECOVERY.md); not executed. |

## 2. Changes and evidence by objective

### 2.1 Original UI Generate/Export button integration (objective 1)

**Root cause of the Phase 3D gap:** the original frontend polls
`/settings/machine_info/?method=get_brain_info` every 2 s and overwrites the
Vuex `udiskStatus`; a one-shot lab injection was cleared, so clicking Generate
took the "USB not inserted" branch. The real local UI is designed for a USB
inserted at that point.

**RC3 lab result:** using an isolated x86 QtWebEngine container with the
**unmodified original vendor** `main.qml` and Fluidd Pad frontend, the
compatible x86 `sp_shell`, RC2 nginx (80/8000), real vendor Django 8004,
RC3 pooled routing proxy 8005 and the real local MCU builder 8070:

1. selected STM32 / STM32F401 / 64KiB bootloader / Serial USART1 PA10/PA9 in
   the original UI;
2. simulated only the hardware state in-page (serial `UI-LAB-RC3-0001`, USB
   inserted) with a 50 ms lab timer;
3. clicked the original `.generate-btn`; the original frontend issued
   `compileConfig`; the shell returned the real generated Kconfig; the
   original frontend POSTed `/settings/printer/bin/ method=async_complie_klipper`
   to the real local builder;
4. the real builder compiled `klipper.bin` **36,444 B**, SHA-256
   `7e3fbd747bbc63f6ed4556df69967854da73fa5839f51d8d0048b838b353ff9c`,
   embedded version `v0.14.0+c9559fa-20261223_204024-Revision-PC`;
5. the original export dialog opened; Export → Export to USB flash drive →
   select USB stick → OK showed **`Export successful!`**;
6. the exported `/mnt/exUDISK/klipper.bin` SHA-256 equals the builder output
   and manifest hash (`hash_match: true`).

Evidence: [ui-rc3-e2e.json](../artifacts/phase3e/ui/ui-rc3-e2e.json) and six
original-UI screenshots in [artifacts/phase3e/ui/](../artifacts/phase3e/ui/).
Driver scripts: [phase3e_ui_full.py](../tests/portable-shell/phase3e_ui_full.py)
(reproducible lab flow) and helper probes.

**Lab honesty notes:**

- The target ARM compiler under QEMU took **225.7 s**, just past the
  frontend's built-in ~210 s polling window (first poll 30 s, then 30 × 6 s).
  After 190 s the driver called the **original component's own
  `searchResult()`** method four times (recorded `manual_poll_calls`) so the
  real result poll/timer could complete; no vendor frontend code was edited.
  The Phase 2D physical build was 65.96 s, well inside the window.
- The lab used the compatible x86 `sp_shell`, not vendor `qt-browser`; actual
  physical click-through remains an acceptance gate.
- No Moonraker/Klipper instance was active for this UI run (header showed
  0/0 °C); the Generate/Export path did not require status WebSockets. The
  services were validated separately in the four-instance lab.
- UI page was served by preserved RC2 nginx; the RC3 nginx change is the
  builder-route loopback ACL, validated separately in §2.6.
- A first driver run lost its CDP WebSocket during the long build; the UI
  remained alive and successful state was recovered. The consolidated `ok:true`
  result is from the second full run with reconnect support.

### 2.2 Routing proxy RSS growth (objective 2)

**Root cause:** RC2 used `ThreadingHTTPServer`, spawning a new thread per
request. Under the target ARM64 Python 3.12.16/QEMU runtime this retained
~42 kB RSS per request even though thread count returned to baseline; it was
not a thread-count leak. The old proxy also did not set `close_connection` on
responses.

**Fix in `revival/mcu_builder/routing_proxy.py`:**

- fixed `ThreadPoolExecutor` (default 8 workers; env/CLI override) with a
  bounded queue (default 32) and 503 backpressure instead of unbounded thread
  spawning;
- one explicit `http.client` upstream connection per request, always closed;
  `Connection: close` sent to upstream and to client; `close_connection=True`
  on every response so keep-alive clients cannot pin a worker;
- 16 MiB request-body guard; concise error handling; health reports
  `workers`/`queue`;
- pins updated to the new file hash; existing routing tests updated.

Target-runtime benchmark (real RC2/RC3 proxy under ARM64 Python/QEMU, loopback
HTTP upstream; isolated from device):

| Run | Requests | Start → end RSS | Delta | Threads start → end |
|---|---:|---:|---:|---:|
| RC2 old | 300 | 56,284 → 70,124 kB | **+13,840 kB** | 2 → 3 |
| RC2 old | 1500 | 46,900 → 110,052 kB | **+63,152 kB** | 2 → 3 |
| RC3 new | 300 | 51,196 → 51,568 kB | +372 kB | 3 → 3 |
| RC3 new | 3000 | 47,284 → 47,660 kB | +376 kB (plateau) | 3 → 3 |

In the 24-sample final-image lab (four real Klipper/Moonraker instances,
builder, proxy, ~15 s samples), proxy RSS was **58.0 MB at every sample**
(first=last=min=max), CPU lock steady, all health checks passed. Evidence:
[proxy-rss-benchmark.json](../artifacts/phase3e/proxy-rss-benchmark.json),
[rc3-final-image-lab.json](../artifacts/phase3e/rc3-final-image-lab.json);
reproducer: [phase3e_proxy_rss_benchmark.py](../tools/phase3e_proxy_rss_benchmark.py).

### 2.3 Isolated slot-2 Moonraker timeout (objective 3)

The RC2 2-hour run had one error in 240 samples: slot 2 at
`2026-12-22T06:50:15Z` returned `timed out` from a **3.0 s** client HTTP
timeout. At that sample all children were alive, slots 1/3/4 succeeded, and
all four RFC6455 WebSocket handshakes passed; the next sample 30 s later was
clean. No process exited/restarted.

Host evidence: WSL2 guest journal shows memory-pressure notifications across
06:45–06:51Z, an order-7 page-allocation failure at `06:46:22Z` under
`hv_pri_chan vmbus_add_channel_work` and another at `06:51:18Z`; no OOM kill
in the run window (a later OOM at 12:04:15Z is outside the run). Windows
Volsnap/NTFS events at 06:46:51Z are concurrent but not established as the
trigger. This supports a brief host/guest scheduling stall crossing the 3 s
deadline, not a persistent Moonraker defect; a simultaneous Moonraker-side
stall cannot be fully excluded because exact per-process logs/µs timings from
that run were unavailable.

**RC3 action:** no production Moonraker change; keep the raw timeout visible;
run physical acceptance on a quiet host and record request timings/memory
pressure. Evidence: [moonraker-timeout-analysis.json](../artifacts/phase3e/moonraker-timeout-analysis.json),
[moonraker-timeout-host-events.json](../artifacts/phase3e/moonraker-timeout-host-events.json),
[PHASE3E_MOONRAKER_TIMEOUT.md](PHASE3E_MOONRAKER_TIMEOUT.md).

### 2.4 Vendor-compatible minimal-write SWU (objective 4)

Evaluated by deriving the vendor descriptor with only the two `awuboot` image
entries removed; kernel/rootfs devices, both `bootenv` branches and top-level
`swu_*` cleanup remain. The stock `swupdate v2019.11.0 --check` reports
`successfully checked`; its file trace lists `sw-description`, `kernel`,
`rootfs`, `cpio_item_md5` and **no `uboot`**. `config.ini` round-trips through
the stock Creality plugin.

**Verdict: CONDITIONAL-GO candidate.** RC3 builds both:

- **Full RC3 (default first acceptance):**
  `t800-sonic_lcd-ab_1.0.6.54.23.swu`, 501,998,080 B, SHA-256
  `a9ee8d75…bcf9a`, MD5 `23e5c2f0668c9831eaa0aedff39bf347`, config.ini SHA-256
  `e69545a5…a8c8`, metadata version `20261223195224`. Same vendor A/B + U-Boot
  write path as official 54.20/RC2, stock-checked.
- **Minimal-write candidate (separate approval):**
  `t800-sonic_lcd-ab_1.0.6.54.23.swu` in `swu-rc3-minimal/`, 500,981,760 B,
  SHA-256 `39af26b8…e673`, MD5 `c72c80344add56fd1837bf6d9732e2fe`, config.ini
  SHA-256 `4c10d2e5…71a5`, metadata version `20261223195243`. Omits only the
  1,015,808-byte U-Boot image write; kernel/rootfs and all env commits remain.

The minimal variant has not been physically executed. It should be used only
from the verified official 54.20 stock slot and only after owner approval,
with the full SWU as fallback. Evidence:
[swu-minimal-eval.json](../artifacts/phase3e/swu-minimal-eval.json),
[rc3-swu-manifest.json](../artifacts/phase3e/rc3-swu-manifest.json),
[rc3-swu-minimal-manifest.json](../artifacts/phase3e/rc3-swu-minimal-manifest.json),
[PHASE3E_SWU_MINIMAL_WRITE.md](PHASE3E_SWU_MINIMAL_WRITE.md); tooling:
[phase3e_swu_eval.py](../tools/phase3e_swu_eval.py), `phase3_swu.py --no-uboot`.

### 2.5 Legacy MCU quarantine impact (objective 5)

RC2 moved all 32 legacy prebuilt MCU assets (983,354 B) out of the stock UI
path; RC3 keeps the quarantine. A live offline vendor Django 2.2/Ender-3
probe and vendor `PRINTER_LIST` evaluation (50 profiles: 27 Ender, 18 CR, 2
Flsun, 2 Prusa, 1 Sermoon) verified:

| Workflow | Verdict |
|---|---|
| BootGuide model list / printer selection | **preserved** (all 50 profiles returned; no existence filtering) |
| BootGuide config install (`origin_file` → printer.cfg) | **preserved** (50/50 templates; live copy created config; normal stock adaptation) |
| BootGuide USB/SD prebuilt firmware copy (`is_card`, 40 models) | **BROKEN — silent false success**: all `origin_bin` inputs missing; backend returns `code 0000 success` with empty exUDISK and an ENOENT in its log; wizard advances. 34 also lack serial variant. |
| BootGuide prebuilt line-write (`is_line`, 10 models) | **BROKEN**: all 10 `line_hex` and all 7 `serial_line_hex` missing; frontend passes the absent paths to `line_write_printer`/avrdude or STM32 writer. No hardware flash attempted. |
| Firmware Tools Generate/Export/LineBrush with v0.14 local builder | **preserved** (does not read quarantined files) |
| Factory reset / system upgrade / recovery scripts | **no path dependency found** (static analysis only) |
| `/files/ copy_file` with a quarantine path | **still copies** old binaries to exUDISK — quarantine is not an authorisation boundary |
| Direct nginx download of `printer_config/firmware/...` | 404 by design (no quarantine alias) |

**RC3 decision:** keep quarantine, do not restore legacy assets, do not claim
BootGuide prebuilt flashing works. RC3 does not patch compiled vendor
`files/models` or the minified frontend; making `copy_file` fail loudly and
hiding stale BootGuide branches requires a vendor-code patch that was not
attempted in this phase. Acceptance must explicitly avoid BootGuide firmware
copy/line-write and use Firmware Tools Generate/Export. Evidence:
[legacy-mcu-quarantine-impact.json](../artifacts/phase3e/legacy-mcu-quarantine-impact.json)
(186 KB, includes all 50 profile classifications and live probes),
[PHASE3E_QUARANTINE_IMPACT.md](PHASE3E_QUARANTINE_IMPACT.md),
[phase3e_quarantine_impact.py](../tools/phase3e_quarantine_impact.py).

### 2.6 Runtime integrity, builder access, permissions (objective 6)

**Full-tree release integrity** (`phase3_release.py`, new schema
`sonicpad-phase3e-full/1`):

- `.phase3.json` now records `files` (legacy tracked map), `full_files` (every
  regular file except the manifest), `symlinks` (target + hashed resolved
  content), `directories` (exact set), and a canonical `full_tree` summary
  (`regular_files`, `symlinks`, `directories`, `total_bytes`, tree `sha256`).
- `verify_path` for RC3 detects modified/added/missing files, extra/missing
  dirs, extra/changed/unsafe symlinks, tracked-file-to-symlink substitution and
  manifest-summary tampering. Full verification runs at stage, install, seed,
  offline trial, activate and commit; an activation→commit manifest anchor
  (`manifest_sha256`) prevents swapping the manifest mid-trial.
- Legacy RC1/RC2 tracked-only manifests remain verifiable for rollback but are
  refused for non-`rc1`/`rc2` names (no silent downgrade).
- RC3 release manifest in the lab stage: **8,187 regular files, 1,049 symlinks,
  746 dirs, 273,976,449 bytes**, canonical tree SHA-256
  `92446b350e703e005f6ae42f0744c57ea2c3ff6d24a7f61ae2173d36925314ef`.
  Full verification measured 1.57 s on x86; not run in the 5 s health loop
  except at trial verification/commit.

**Builder access control** (`phase3_rootfs.py` nginx patch):

- both `^~ /api/feedback/update_klipper_bin` and `^~ /settings/printer/bin`
  are now loopback-only (`allow 127.0.0.1; allow ::1; deny all;`) with
  `client_max_body_size 256k`; methods unchanged; normal `/settings` proxy
  untouched.
- Stock nginx 1.17.7 syntax test passed on the fully patched config; live
  functional test: loopback health 200, loopback builder route allowed
  (upstream down → 502), LAN-IP builder route **403**, LAN-IP
  `/settings/printer/bin` **403**.
- Consequence: remote LAN browser firmware generation is intentionally
  blocked; on-device original UI is same-origin loopback and remains supported.

**Permissions** (`runtime_boot.sh`):

- `umask 022`; all runtime-created and existing data directories
  (`sonicpad/` trees, `printer_config*`, `printer_logs*`,
  `.crealityprint/{upload,video,snapshot}`, `.sonicpad_moonraker/slot*/database`)
  are explicitly `chmod 0755` root-owned, non-recursive, with symlink refusal.
- `/mnt/UDISK` mountpoint itself remains stock `1777` (documented; root
  services write; data dirs beneath are not world-writable). No unprivileged
  vendor init service was found; nginx config uses `user root;`, gunicorn/
  runserver and Klipper/Moonraker procd jobs run as root.

Evidence: `phase3_release.py`, `phase3_rootfs.py`,
`phase3_runtime_manager.py`, `runtime_boot.sh`,
[test_phase3e_integrity.py](../tools/test_phase3e_integrity.py),
[test_phase3e_permissions.py](../tools/test_phase3e_permissions.py),
[rc3-rootfs-manifest.json](../artifacts/phase3e/rc3-rootfs-manifest.json),
[final-tests.log](../artifacts/phase3e/final-tests.log),
[routing-proxy-tests.log](../artifacts/phase3e/routing-proxy-tests.log).

### 2.7 Real legacy migration validation (objective 7)

Real archives were decrypted only into disposable WSL working copies; their
plaintext SHA-256 matches the private Phase 1 manifest. No real LMDB exists
in the preserved UDISK tar, overlay tar or full p12 image. The real store is
the stock SQLite `/root/printer_data/database/moonraker-sql.db` (69,632 B;
namespace 18, table_registry 4, authorized_users 1, job_history 0,
job_totals 6; integrity ok). Four real config dirs are present; only slot 1
has a custom `printer.cfg` and custom `moonraker.conf`; the stock default MD5
record is absent for slot 1 so the patched stock init keeps it.

**Defects fixed:**

- `moonraker_config.py` disabled every `[update_manager *]` section; it now
  disables only `[update_manager client ...]` and preserves the real user's
  `[update_manager moonraker]` and `[update_manager klipper]` settings.
- `legacy_moonraker_migration.py` now falls back to a conservative real
  SQLite copy when no LMDB exists (private copy, WAL sidecars included,
  integrity check, SQLite backup API, atomic target, source hash unchanged,
  idempotent, target only if absent).

Disposable-copy validation with vendor Python 3.7: slot 1 config migrated
(only client sections disabled; `.pre-rc2.bak` byte-identical; all other
sections/keys preserved), slots 2–4 unchanged, second run idempotent; real
SQLite migrated to slot1 with integrity ok and identical counts, original
unchanged, second run `already-migrated`. All 11 aggregate checks PASS; real
LMDB is honestly **NOT_APPLICABLE**. Evidence:
[legacy-migration-real.json](../artifacts/phase3e/legacy-migration-real.json),
[PHASE3E_MIGRATION_VALIDATION.md](PHASE3E_MIGRATION_VALIDATION.md),
[phase3e_real_migration_test.py](../tools/phase3e_real_migration_test.py),
[test_phase3e_migration.py](../tools/test_phase3e_migration.py).

### 2.8 RC3 build and validation (objective 8)

Build inputs: RC2-neutral runtime archive SHA-256 `b2798837…be11`, pinned
Klipper v0.14.0 source `ab4d61a9…1d03`, official 54.20 extraction. Builder
pins updated for the RC3 pooled proxy (`281ccb00…8e1c`). Final artifacts:

| Artifact | Bytes | SHA-256 / MD5 |
|---|---:|---|
| `rootfs-rc3.sqsh` | 490,008,576 | `97ca05241e80c1f6cbfeaee83ba2faac53eb67011abbd3c0db9c1ac0487a5545` |
| `release-rc3.tar.gz` | 103,282,030 | `20cac245c789ebbd3422cf62a108f9107c1bb486f28d654869525f5f1f80741c` |
| full SWU `t800-sonic_lcd-ab_1.0.6.54.23.swu` | 501,998,080 | SHA-256 `a9ee8d75607894d5196153f157a2927f95b28561e89f8934bc57f2d2b35bcf9a`; MD5 `23e5c2f0668c9831eaa0aedff39bf347` |
| full `config.ini` | 195 | SHA-256 `e69545a5e15a70af5178e4e2b9d58cc4c88edaab83dd656dfdaec3c08088eac8` |
| minimal SWU | 500,981,760 | SHA-256 `39af26b8443ed158b16a0b35001053e39172dfa841d77f4a6970423a99ebe673`; MD5 `c72c80344add56fd1837bf6d9732e2fe` |
| minimal `config.ini` | 195 | SHA-256 `4c10d2e5448796fd9edd8ddde63ee5c09302ada5b939302831d51485b9df71a5` |

SquashFS fits 512 MiB with **46,862,336 B (44.69 MiB) headroom**. Kernel
`f2c44754…54f9` unchanged; full SWU U-Boot `75cafea0…4b8e` unchanged; stock
`swupdate --check` passes for both variants.

Validation performed:

- **63 Phase 3 unit tests + 8 routing proxy tests pass** (0 failures;
  `final-tests.log` and `routing-proxy-tests.log`).
- **Final SquashFS extraction** to a disposable chroot: 3,854 dirs, 916
  symlinks, 21 hardlinks; `/etc/sonicpad-release` `1.0.6.54.23-rc3`;
  32 quarantine files present and original firmware dir absent; nginx config
  ACLs present; nginx syntax `ok`.
- **Fresh boot-seed** with separate tmpfs UDISK: `runtime_boot.sh` rc 0; seed
  checksum passed; release extracted/verified; config/LMDB migrations ran;
  `current -> releases/rc3`; `state/runtime-ready`; all created data dirs
  `0755 root:root`.
- **Final-image four-instance real lab** on the extracted RC3 image: **24/24
  samples**, zero API errors, all four slots ready/idle on every sample,
  4/4 RFC6455 WebSockets on every sample, Klipper/Moonraker stayed alive;
  builder ~63.5 MB; proxy **58.0 MB flat**. (`service_control.verify_all` was
  not imported because the helper module was not copied into that chroot;
  this is a harness omission only; equivalent `/server/info` + `print_stats` +
  WebSocket checks passed.)
- **Leakage scan** of the final rootfs: `rc3-release-scan.json`; 0 unresolved
  hits in workspace/host/token/fixture categories.

Evidence: [rc3-rootfs-manifest.json](../artifacts/phase3e/rc3-rootfs-manifest.json),
[rc3-swu-manifest.json](../artifacts/phase3e/rc3-swu-manifest.json),
[rc3-swu-minimal-manifest.json](../artifacts/phase3e/rc3-swu-minimal-manifest.json),
[rc3-release-summary.json](../artifacts/phase3e/rc3-release-summary.json),
[rc3-final-image-lab.json](../artifacts/phase3e/rc3-final-image-lab.json),
[rc3-release-scan.json](../artifacts/phase3e/rc3-release-scan.json).

### 2.9 Final physical acceptance procedure (objective 9)

The complete gates, stop conditions, recovery branches and explicit non-goals
are in [PHASE3E_ACCEPTANCE_RECOVERY.md](PHASE3E_ACCEPTANCE_RECOVERY.md). It
requires the preserved official stock B slot, verified FEL/UART recovery and
the full RC3 SWU as default; the minimal-write candidate is conditional and
separately approved. It also adds RC3-specific checks for loopback-only
builder access, non-world-writable data dirs, real SQLite migration, proxy
RSS, and an explicit prohibition on BootGuide legacy firmware copy/line-write.

## 3. Remaining limitations and pre-public gates

1. **No physical execution** of RC3: no A/B boot, USB/SWU install, procd PID-1
   startup/respawn/shutdown, real MCU/printer run, or vendor `qt-browser`
   click-through. These remain acceptance gates.
2. **Minimal-write SWU** passes only stock `swupdate --check` and static
   bootenv analysis; bootenv application without `awuboot` is physically
   unproven. Full SWU is therefore default.
3. **BootGuide legacy firmware workflows are degraded by quarantine**:
   card copy silently reports success while doing nothing (40 models); line
   write lacks its firmware inputs (10 models); quarantine is not an API
   authorization boundary. RC3 documents and forbids these workflows but does
   not patch compiled vendor code.
4. **Full-tree hashing is tamper-evidence, not a signature**; a root-level
   attacker can rewrite manifest and tree. Archive SHA-256 remains the external
   anchor. Legacy RC1/RC2 manifests remain tracked-only by design.
5. **Builder access** is loopback-only; remote LAN browser generation is
   intentionally not available (use the on-device UI). No TLS/user auth on
   other vendor UI routes is introduced.
6. **Permissions**: `/mnt/UDISK` itself remains stock 1777; only data dirs
   beneath it are tightened. Existing files keep their modes (non-recursive
   chmod).
7. **The one Moonraker timeout** is best explained by host memory pressure;
   no exact per-request timings/per-process logs from that event remain.
8. **Real LMDB migration** is N/A on this snapshot; only the real SQLite path
   was proven. `moonraker.conf` migration is validated on this device's real
   configs, not all possible user configurations.
9. **The UI E2E lab needed extra `searchResult()` polls** because QEMU was
   slower than the frontend's poll window; physical build timing should be
   confirmed within the normal window during acceptance.
10. **RC3 private raw images/SWUs are preserved outside git** under
    `H:\Ai projects\SonicPad\artifacts\phase3c\private\rc3\` (RC1/RC2 remain
    untouched under `.../private/rc1/` and `.../private/rc2/`). The repository
    contains only sanitized manifests/evidence and source/tools.

## 4. Reproduce the offline checks

```sh
# Unit and proxy tests
cd revival/tools && PYTHONPATH=. python3 -m unittest discover -s . -p 'test_phase3*.py'
cd revival && PYTHONPATH=. python3 tests/phase2b/test_routing_proxy.py

# Build RC3 (needs private runtime archive, pinned builder and official extraction)
cd revival/tools
python3 phase3_build_rc3.py \
  --runtime /root/c2/c3-runtime-bundle.tar.gz \
  --official-rootfs /root/phase2/official-1.0.6.54.20 \
  --official-swu-dir '/mnt/h/Ai projects/SonicPad/artifacts/firmware/extract-1.0.6.54.20/swu' \
  --work /root/phase3e-build

# Proxy RSS comparison
python3 phase3e_proxy_rss_benchmark.py --proxy old --requests 1500 --result /tmp/old.json
python3 phase3e_proxy_rss_benchmark.py --proxy new --requests 3000 --delay 0.01 --result /tmp/new.json

# Real-config migration validation on disposable copies (inputs stay private)
python3 phase3e_real_migration_test.py
```

## 5. Evidence index

| Path | Purpose |
|---|---|
| [ui-rc3-e2e.json](../artifacts/phase3e/ui/ui-rc3-e2e.json) + [ui/](../artifacts/phase3e/ui/) | Original-UI Generate→Export evidence, screenshots, hash match, QEMU latency/poll note |
| [proxy-rss-benchmark.json](../artifacts/phase3e/proxy-rss-benchmark.json) | Old vs new proxy RSS target-runtime benchmark |
| [moonraker-timeout-analysis.json](../artifacts/phase3e/moonraker-timeout-analysis.json), [moonraker-timeout-host-events.json](../artifacts/phase3e/moonraker-timeout-host-events.json) | Isolated timeout + host memory/event evidence |
| [swu-minimal-eval.json](../artifacts/phase3e/swu-minimal-eval.json) | Descriptor diff + stock `swupdate --check` for minimal-write |
| [legacy-mcu-quarantine-impact.json](../artifacts/phase3e/legacy-mcu-quarantine-impact.json) | 50-profile quarantine impact audit + live probes |
| [legacy-migration-real.json](../artifacts/phase3e/legacy-migration-real.json) | Real-config + real-SQLite disposable migration checks |
| [final-tests.log](../artifacts/phase3e/final-tests.log), [routing-proxy-tests.log](../artifacts/phase3e/routing-proxy-tests.log) | 63 + 8 passing tests |
| [rc3-rootfs-manifest.json](../artifacts/phase3e/rc3-rootfs-manifest.json), [rc3-swu-manifest.json](../artifacts/phase3e/rc3-swu-manifest.json), [rc3-swu-minimal-manifest.json](../artifacts/phase3e/rc3-swu-minimal-manifest.json) | Final RC3 build hashes and stock checks |
| [rc3-final-image-lab.json](../artifacts/phase3e/rc3-final-image-lab.json) | 24-sample final-image four-instance lab, proxy RSS flat |
| [rc3-release-scan.json](../artifacts/phase3e/rc3-release-scan.json) | Final rootfs leakage scan |

**Final statement:** RC3 is a legitimate offline release candidate for physical
acceptance, not a proven physical release. Its remaining physical gates and
the two explicitly degraded legacy BootGuide firmware branches are recorded
above and in the acceptance procedure. No RC1/RC2 backup or artifact was
deleted, reset or overwritten.
