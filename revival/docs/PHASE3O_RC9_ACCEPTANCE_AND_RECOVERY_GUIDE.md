# RC9 acceptance and recovery guide

**Candidate:** `1.0.6.54.29` / `rc9` / `1.0.6.54.29-rc9`
**Private bundle:** `H:\Ai projects\SonicPad\artifacts\phase3c\private\rc9`
**Status:** verified offline private package; **not installed and not physically accepted**

## 1. Verify the package before any installation

Run from the private bundle directory:

```text
sha256sum -c SHA256SUMS
```

Expected key identities (SHA-256):

| File | SHA-256 |
|---|---|
| `rootfs/rc9.sqsh` | `b4af7691778e8e13d020653bc38403d5f4ee391b8c8c9769b7eb1668a0209c07` |
| `rootfs/release-rc9.tar.gz` | `efd24f8121cecd049efbe987da449bf7ae1b0d0a37304ec71569182e658205c6` |
| `full/t800-sonic_lcd-ab_1.0.6.54.29.swu` | `1d14e831a37dd6800b1b70ae8a378faba04f221f9b619786a9e022571bd9b6da` |
| `minimal/t800-sonic_lcd-ab_1.0.6.54.29.swu` | `4b7790f6aa8a04d0d63de3e3855ac2c3f87c7ad5a29dc1df35bda6656acb96c8` |
| `img/t800-sonic_lcd_uart0-1.0.6.54.29.img` | `91f0363056dfedd3a747fc5dcd48a05d0ad0037f6685651ba4c19c43e041aa06` |

Use `full/config.ini` with the full SWU and `minimal/config.ini` with the
minimal SWU. Do not mix config.ini metadata across variants. Do not use the
historical defective RC8 package.

## 2. Pre-installation gate (separate owner approval required)

1. Confirm the device is idle, no print is running, the printer is cold/safe
   to service, and the network is preserved for management.
2. Record current slot, `fw_printenv`, `current`/`previous`, `runtime-ready`,
   health, slot B state and the rootfs markers.
3. Back up user printer configs, registration, calibration, history DBs,
   G-code files and state; verify the backup off-device.
4. Decide the target: normal update uses a stock USB SWU; factory/recovery
   uses the PhoenixSuit/FEL IMG only with a separate destructive approval.
5. Confirm stock recovery/FEL resources remain available. Installation must
   be performed by the owner or under explicit instruction; Phase 3O does not
   authorize flashing.

## 3. Slot effects

Current live RC8 is active on **slot A** (`/dev/mmcblk0p7`), with RC7 retained
on slot B (`/dev/mmcblk0p8`). The shared persistent overlay is **not**
independently preserved by A/B switching.

* **Full USB SWU:** writes **slot B** with RC9 (RC9 rootfs/kernel + U-Boot),
  retains the current raw slot A (RC8), and switches boot to slot B.
* **Minimal-write USB SWU:** same slot B update/switch; omits only the
  official U-Boot write.
* **PhoenixSuit IMG:** factory/recovery image; overwrites **both** slots and
  boots slot A. It is not the normal update path and has no rollback slot.
* **No automatic boot-slot fallback is assumed.** Release rollback uses the
  shared UDISK `current`/`previous` pointers and one previous runtime release
  while the alternate slot remains untouched. Legacy V1.11.04 is not
  retained.

## 4. After an approved RC9 USB update

Require all of the following before calling the update accepted:

1. Active slot/rootfs marker is RC9 (`1.0.6.54.29-rc9`, runtime `rc9`); the
   boot slot matches the selected SWU branch.
2. Trial/commit state is honest: no pending trial, no stale rejection marker,
   `current=releases/rc9`; a healthy trial commits through the 180 s policy.
3. Health reports `healthy=true`, `failure_streak=0`, no unexpected Klipper
   errors; all four Moonraker ports, Klipper/MCU, builder, routing proxy/OTA
   isolation and native services started automatically without SSH hotfixes.
4. Existing printer configs, calibration, history rows and UI data are
   preserved; original UI, multi-printer/status/discovery and TLS work.
5. Run a supervised real print and a clean reboot; verify persistence and
   monitor for unexplained service restarts. The prior RC8 transient remains
   an open observation.

If RC9 fails readiness or health, stop and preserve evidence; let the
release-manager rollback restore the previous runtime when safe. Do not erase
rejection/pending markers manually and do not attempt a blind second flash.

## 5. Recovery options

* **Normal rollback:** the release manager's verified previous runtime
  (`previous` pointer) plus the untouched alternate raw slot; use only
  audited manager/init paths.
* **Stock USB recovery:** use a separately approved, verified stock/RC9 SWU
  appropriate to the current slot; follow the slot-effect/backup checks above.
* **PC/FEL recovery IMG:** `img/t800-sonic_lcd_uart0-1.0.6.54.29.img` is a
  standalone PhoenixSuit/IMAGEWTY v3 image for factory or recovery use. It
  overwrites both slots and requires separate owner approval and verified
  backups; Phase 3O did not flash it.

## 6. Known limitations to keep explicit

* No physical RC9 install, cold boot, print or reboot test has been run.
* Owner reports successful real printing and reboot on repaired RC8, not a
  fully instrumented acceptance test; the original RC8 artifact remains
  defective historical.
* The isolated lab covered one simulated host MCU + Klipper + four Moonraker
  instances and print pause/resume/cancel; vendor backend/nginx/original UI
  browser and builder Generate/Export remain device/owner gates.
* External cloud reporting is disabled, automatic power-loss recovery is
  unqualified/disabled, SLR/LIDA/AI motion remains blocked, V3 SE/KE remain
  unsupported, and physical multi-MCU/camera/factory-reset/FEL acceptance is
  pending.
