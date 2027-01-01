# RC10 acceptance and recovery guide

**Candidate:** `1.0.6.54.30` / `rc10` / `1.0.6.54.30-rc10`  
**Private bundle:** `H:\Ai projects\SonicPad\artifacts\phase3c\private\rc10`  
**Status:** verified offline private package; **not installed, not flashed and
not physically accepted**. This guide is a physical-validation and recovery
aid, not authorization to flash. RC9 live remains **NO-GO**.

At the last Phase 3P **read-only** snapshot (no RC10 live contact has been
made), the device had RC9 rootfs `1.0.6.54.29-rc9` on active slot B
(`root=/dev/mmcblk0p8`, `bootB/rootfsB`) with the effective runtime rolled back
to RC8, a rejection marker, the configured printer paused/shutdown and the
CH341 USB MCU absent. Job 000009 had been paused since ~2026-12-31T18:54Z.
**Re-verify everything read-only before any physical action; do not assume
this snapshot is still current.**

## 1. Verify the private package first

From the private bundle directory:

```text
sha256sum -c SHA256SUMS
```

Expected key identities:

| File | SHA-256 |
|---|---|
| `rootfs/rc10.sqsh` | `32d517f141c17bac1a1109aad19318c81c3f057e4e0fd1254546cd698e97c8ab` |
| `rootfs/release-rc10.tar.gz` | `4657003dc2e41a724418abd62beb50ea068ab8edf9c261ed148e5369dd66aa7f` |
| `full/t800-sonic_lcd-ab_1.0.6.54.30.swu` | `371df3f7bbca21bcb334cc6e98fbb01a9ac3734e3c3c4037d161606a1aef1605` |
| `minimal/t800-sonic_lcd-ab_1.0.6.54.30.swu` | `396693b7d981dd4d0e406f775eb4f221ed6e4483561d3c40cd90b2fd25a87d73` |
| `img/t800-sonic_lcd_uart0-1.0.6.54.30.img` | `26ea7014c7305737538627b623be938f6ad2cb96f9d24cf1b2b7aebcb68f46ed` |
| `full/config.ini` | `6ce4f9f7414542fada284b56c4c0b31b528140f4b9e0dc4322e7ea65cab61c6a` |
| `minimal/config.ini` | `53e638ef75a1cbf11e95d6dbe2bb08a15db988b65d04cf1459bc9b0045bc2b9f` |

Use `full/config.ini` only with the full SWU and `minimal/config.ini` only
with the minimal SWU. Do not mix `config.ini` variants. Do not install any
historical RC8 or RC9 package as a stable release.

## 2. Pre-installation gate (separate owner approval required)

1. **Hardware disposition first.** Confirm the printer is cool/safe and
   explicitly dispose of the paused job 000009 through an approved path. Do
   not auto-resume it. Inspect/reseat the CH341 USB MCU connection only when
   safe; confirm Klipper/MCU readiness and heaters at target 0 before any
   update. Do not flash while job disposition or MCU state is unknown.
2. **Read-only record.** Capture active slot/kernel command line,
   `fw_printenv`, `/etc/sonicpad-release`, `current`/`previous`,
   `runtime-ready`, `runtime-identity.json`, health, rejection markers,
   overlay manifest/ledger, job/history and printer readiness. RC10 was built
   without touching the device.
3. **Verified backup.** Back up user printer configs, registration,
   calibration, history databases, G-code, UI data and shared-overlay state;
   verify the backup off-device before any destructive operation.
4. **Choose the artifact.** Normal USB update uses a stock USB SWU (full or
   minimal). The PhoenixSuit/FEL IMG is only for a separately approved
   factory/recovery operation. Confirm stock recovery/FEL resources are
   available.
5. **Approve and supervise.** Installation must be performed by the owner or
   under explicit instruction. Verify the exact artifact files against the
   hashes above immediately before use. Phase 3Q does not authorize flashing.

## 3. Slot effects and compatibility

The last known live state was **active slot B** (`/dev/mmcblk0p8`) with RC9
rootfs. Re-confirm the active slot; the selected SWU writes the opposite slot
per its generated `slot_effects`:

* From **bootB** (last known), a normal RC10 SWU writes **slot A**
  (`bootA`/`rootfsA`), switches boot to slot A and leaves raw slot B (RC9
  rootfs) in place. The full SWU also writes U-Boot; the minimal SWU omits
  only the U-Boot write. Raw slot B's RC9 rootfs has a known boot/runtime
  defect and is not a guaranteed working fallback.
* From bootA, the same rule applies in reverse: writes slot B and boots slot
  B.
* The shared persistent overlay and runtime data are **not** preserved
  independently by A/B switching. RC10 migrates recognized RC9/RC7/RC6/RC4
  and live overlay payloads (final-rootfs rehearsal 7/7) and preserves
  unknown custom content fail-closed; verify backups and inspect migration
  results.
* **No automatic raw-slot boot fallback is assumed.** The project release
  manager can roll back one previous runtime release through shared UDISK
  `current`/`previous`; it does not recover an overwritten raw slot and does
  not retain legacy V1.11.04.
* The PhoenixSuit IMG overwrites **both** slots and boots slot A. It is not a
  rollback-preserving update and requires separate destructive approval.

## 4. Acceptance checklist after an approved RC10 USB update

Require **all** of the following before calling RC10 accepted. Record
screenshots/log excerpts read-only, without publishing private G-code,
serials/MACs or credentials.

### 4.1 Identity and boot lifecycle

- [ ] Active rootfs marker is `rootfs=1.0.6.54.30-rc10`, `runtime=rc10`,
      `base=1.0.6.54.20`; boot slot matches the SWU branch.
- [ ] No stale rejection/pending marker; `current=releases/rc10` (or the
      expected committed release); trial completed honestly within policy;
      `runtime-ready` contains the **current kernel `boot_id`** and
      `release=releases/rc10`.
- [ ] `health.json` and `runtime-identity.json` report installed rootfs
      `1.0.6.54.30-rc10` and effective runtime `rc10`, `mismatch=false`,
      `fallback=false`, no rejection. A fallback to RC8/RC9 must remain
      visible and must not be presented as successful RC10.
- [ ] `GET /sonicpad/runtime-status` returns that JSON with `no-store`;
      original UI/backend loads without SSH hotfixes.
- [ ] All expected services start automatically from the active release:
      Klipper/MCU, four Moonraker instances, builder, routing proxy/OTA
      isolation, health and vendor backend. Investigate any delayed start,
      unexplained restart or service failure.
- [ ] Native cold boot **and** a clean reboot both commit RC10 without a
      stale-ready race. Monitor at least 15 minutes after the first commit for
      service restarts, health checks, API responsiveness and Klipper errors.

### 4.2 Existing data and services

- [ ] Printer configs, registration, calibration, history rows, G-code and UI
      data are present and consistent; overlay migration is recorded;
      unknown custom content was not silently rewritten.
- [ ] OTA isolation remains enabled and cloud/online firmware update was not
      contacted or enabled. LAN access remains as approved.
- [ ] Four-printer discovery/status and the original UI routes behave as
      expected; no false "connected" status for an absent MCU.

### 4.3 OrcaSlicer upload + print (explicit slot port)

- [ ] For the owner's slot 2, configure the slicer host to use Moonraker port
      **7126** (per-printer host/port is explicit; slot 1=7125, slot 2=7126,
      slot 3=7127, slot 4=7128). Do not rely on port 80 or automatic slot
      selection for slot 2.
- [ ] Upload-only: returns success, creates the file in the shared gcode root,
      and does **not** start a job.
- [ ] Upload + print on slot 2: starts exactly once on slot 2, reports slot 2
      / effective port 7126, and prints normally.
- [ ] Wrong-slot upload+print (e.g. slot 1 via port 7125 while slot 1 is
      unconfigured/offline): returns HTTP 409 with effective slot/port and start
      error; the uploaded file is visible for attribution but no job starts.
      No cross-slot redirect occurs.
- [ ] Busy/paused slot: a new upload+print is rejected visibly (409 or file-in-
      use error); upload-only still behaves as upload. Do not interrupt a
      running job for the test.

### 4.4 Sprite / extruder settings

- [ ] On the touchscreen choose the actual extruder model (DIY / Sprite
      Extruder / MK8). Sprite submits rotation `7.5` and gear ratio `1:1`, not
      the previously stale value.
- [ ] Set rotation/gear through the stock UI/API; confirm readback, valid
      bounds, invalid zero/text/gear rejection without Klipper shutdown, and
      rejection while a job is printing/paused.
- [ ] Save through the vendor/SAVE_CONFIG boundary: confirm backup, Klipper
      restart, and readback of the intended values (`rotation_distance = 7.5`,
      `gear_ratio = 1:1` for the Sprite case). Confirm unrelated calibration,
      pressure advance, macros and includes are preserved.
- [ ] Reboot and re-open the UI; values persist. Physical extrusion/calibration
      remains a separate supervised test.

### 4.5 Pause/resume and material workflow

- [ ] With a supervised print containing an OrcaSlicer-inserted `M25`, the UI
      reports paused with `pause_resume.is_paused=true`; touchscreen/Moonraker
      **Resume** continues from the correct file position exactly once.
- [ ] Standard manual PAUSE, RESUME and cancel work; a RESUME when not paused
      returns a visible error (e.g. HTTP 400 / "Print is not paused") rather
      than HTTP 200 success.
- [ ] Run supervised M600/SWAP_RESUME or filament-break/runout material tests
      with heaters/motion safety checks. Do not rely on the earlier RC8
      material evidence as RC10 acceptance.
- [ ] No automatic resume occurs after MCU loss/shutdown/power loss; paused or
      aborted job state stays truthful and requires explicit owner action.

### 4.6 Safety and separate destructive gates

- [ ] Verify thermal/runaway limits, endstop/probe safety and motion bounds
      under direct supervision before unattended printing.
- [ ] Factory reset and PhoenixSuit/FEL recovery are **not** part of normal
      acceptance. After verified backups and separate approval, test them on a
      disposable accepted fixture; do not combine them with first RC10
      installation.
- [ ] Cameras/SLR/LIDA/AI, V3 SE/KE prtouch_v2/z_compensate, lasers and
      automatic power-loss resume remain outside this acceptance; keep them
      disabled/unsupported unless separately qualified.

## 5. Recovery options

* **Normal runtime rollback:** use only the audited release-manager/init
  paths to return to the verified previous runtime release, and preserve
  rejection evidence. Do not delete rejection/pending markers manually or
  force commit readiness.
* **Stock USB recovery:** use a separately approved, verified stock/RC10 SWU
  appropriate to the active slot and backups. Do not use a mismatched
  `config.ini`; do not blindly repeat a failed flash.
* **PC/FEL recovery:** `img/t800-sonic_lcd_uart0-1.0.6.54.30.img` is a
  standalone PhoenixSuit/IMAGEWTY v3 image for factory/recovery use. It
  overwrites both slots, boots slot A and retains no rollback slot. Use only
  with separate destructive approval and verified backups; Phase 3Q did not
  flash it.
* If boot/health fails: stop, preserve logs/rejection/trial/identity evidence,
  keep the machine safe and do not auto-resume or start a print.

## 6. Known limitations

* No physical RC10 install, cold boot, MCU connection, print, reboot, factory
  reset or FEL recovery has occurred. Offline tests/rehearsals are not
  physical acceptance.
* Chroot runtime rehearsals are not native procd/PID1 or physical A/B
  bootloader tests. The real-component labs use disposable fixtures and a
  simulated host MCU; they do not heat or move the printer.
* Vendor Qt UI, vendor backend and builder Generate/Export were not launched in
  the RC10 integrated lab. Packaged nginx and Moonraker/Klipper were exercised;
  other local phone/browser, camera, USB/Wi-Fi, multi-printer and board-flash
  behavior remains owner-gated.
* CAM-006/007/008 remain vendor-blocked; CAL-009 remains unsupported; SAFETY-005
  laser remains disabled; automatic power-loss resume remains disabled pending
  safety qualification. No mjpg-streamer executable is present in the stock
  rootfs/runtime despite nginx upstream entries.
* LAN HTTP/API/SSH/adbd exposure and legacy kernel/Qt/Python remain as stock;
  no active nginx TLS listener is configured. TLS/auth/recovery-access changes
  require owner network/security policy.

**Verdict:** offline GO for owner review and separately approved physical
validation only. RC9 historical packages remain defective/NO-GO.
