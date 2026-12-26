# Phase 3I — RC7 approval and physical validation plan

**Status:** RC7 artifacts and offline audit are complete. **No physical install is
authorized by this document.** The live device was not modified during RC6 audit or
RC7 build.

## Owner approval gate

Before any RC7 write, obtain explicit approval naming:

1. the exact target SonicPad (`spad-d399`, 192.168.178.70) and chosen path:
   full USB SWU, minimal-write USB SWU, or standalone PhoenixSuit IMG;
2. that the stock updater writes the inactive slot and switches boot to it; from
   current slot A it will overwrite slot B. The IMG overwrites both slots;
3. that RC6's physical audit already failed acceptance and can only be remediated by
   an approved new install; legacy V1.11.04 is not recoverable by this update;
4. that no print/updater is active and no other flash is in progress.

## Expected behavior after approval

- Rootfs marker `1.0.6.54.27-rc7`, `runtime=rc7`, SWU version `1.0.6.54.27`.
- New lower `sonicpad-runtime` runs overlay migration before old overlay scripts.
  `state/overlay-migration.json` is `applied`; backup files+manifest are under
  `sonicpad/overlay-backups/`. Routing proxy effective hash matches desired guarded
  RC7 payload carrying one `--ota-isolation`. Unknown upper hashes cause fail-closed
  conflict rather than silent overwrite. If migration fails, init rolls back partial
  writes and calls the existing runtime boot; no runtime-ready for a half-migrated state.
- `runtime_boot` seeds/verifies rc7 and activates it via `boot-activate`; `current` is
  `releases/rc7`, previous is `releases/rc4` when present, `.phase3-trial` anchors the
  rc7 manifest. Health commits after healthy samples. If rc7 is unhealthy it restores
  rc4 and records `.phase3-activation-rejected`; next boot does not loop.
- Routing proxy PID/cmdline includes `--ota-isolation`; lower rc7 routing_proxy has the
  guard. Do not begin with blocked-method POST probes unless separately approved.
- All four Moonraker services inherit `SSL_CERT_FILE`/`REQUESTS_CA_BUNDLE` pointing at the
  pinned certifi bundle inside `releases/rc7`. Certificate verification remains required.
  Moonraker announcement TLS failures should clear; outbound network availability is
  environmental, not a reason to disable verification.
- Klipper v0.14.0+c9559fa, Moonraker v0.11.0+985c1d0, MCU
  v0.14.0+c9559fa-20261224_215947-spad-d399, original UI/nginx/Qt/Django, all four
  virtual_sdcard paths, BootGuide assets and user printer configs remain intact.
- Slot transition is honest: starting from bootA, first RC7 SWU writes bootB/rootfsB
  and boots B; slot A retains the previous project RC6 rootfs (not legacy V1.11.04).
  No automatic boot fallback exists. Rollback testing needs separate approval and
  console/env access; do not run back-to-back SWUs without first verifying the
  previous slot.
- PhoenixSuit IMG is factory/recovery-only: both rootfs/boot slots become RC7, boots A,
  and no prior slot remains.

## Evidence to capture during approved validation

Timestamps in UTC and local time; release marker; `/proc/cmdline`; fw_printenv slot
variables; active symlinks and trial/ledger/backups; effective hashes of all managed
init scripts and their OTA flag count; routing-proxy cmdline; health state including
trial/rejection; Klipper/Moonraker/MCU versions; four virtual_sdcard paths and roots;
Moonraker TLS logs and trust-store selection; printing/idle safety; system resources and
temperature. Keep all raw private packages and hashes with the acceptance record.
