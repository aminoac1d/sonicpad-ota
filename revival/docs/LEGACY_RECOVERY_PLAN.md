# Legacy Custom Recovery Plan

**Date:** 2026-12-20  
**Status:** preservation and planning only; **no restoration, flashing, reboot or cutover was attempted**.  
**Target:** the existing legacy custom SonicPad V1.11.04 installation.  
**Preservation rule:** original backups are never overwritten; encrypted archives and the recovery key are kept separately.

## 1. What the legacy installation is

Read-only evidence shows:

- The device reports `current_no: V1.11.04`, `current_version: 20231228` in `/mnt/UDISK/.crealityprint/config.yaml` and in the lower rootfs image.
- The current active slot is **A**: U-Boot environment has `boot_partition=bootA` and `root_partition=rootfsA`.
- `rootfsA` and `rootfsB` are **identical custom SquashFS images** (SHA-256 `71341330b45102908ab219228a6e60eced9b21dcba163336f642ecc98af3d9b6`; 435,501,956-byte filesystem; built 2026-05-16).
- `bootA` and `bootB` are **identical custom Android boot images** (SHA-256 `84eeb658e208ac823ae41c4bdca4468023f6b9a060156e59808bdb0500bd354d`).
- The two U-Boot environment copies are identical; `swu_version` remains `1.0.6.43.51`; no pending `swu_*` variables were present.
- The custom rootfs overlays `/usr/share/klipper` (checkout `4cc47cf5`, `v0.13.0-656-g4cc47cf5`) and `/usr/share/moonraker` (checkout `9008485`, `v0.10.0-20`) from `/overlay`.
- Persistent data is split across `/overlay` (partition 9, ext4) and `/mnt/UDISK` (partition 12, ext4). The printer configuration, calibration/PID/input-shaper/bed-mesh settings, logs and UI data live there.
- There is **no official stock rootfs** in either slot. The A/B pair is a mirrored custom installation, not a stock fallback.

## 2. What is preserved

The complete Phase 1 evidence is in the private, encrypted vault and verified by the SHA-256 manifest:

| Artifact class | Contents | Status |
|---|---|---|
| Raw user-area pieces | GPT head/tail, partitions 1–12, reconstructed 7,820,083,200-byte user-area image | Captured; hashes verified; configured as raw backups |
| Boot/area pieces | `mmcblk0boot0`, `mmcblk0boot1` (all zero), eMMC `rpmb` | boot0/boot1 captured; **RPMB read failed (`EIO`) and is not preserved** |
| Filesystem-level copies | UDISK file tar and overlay file tar | Captured; extraction validated; live-consistency caveats apply |
| Metadata | Inventory, environment, manifests, health/transfer logs, printer config/log extracts | Captured; encrypted metadata archive |
| Official stock resources | Official 1.0.6.54.20 package and 1.0.6.43.51 Firmware Helper image/tools | Public resources obtained and hash/archive verified; see stock guide |

Both `rootfsA` and `rootfsB` are retained separately even though they are byte-identical, so either slot can be reconstructed without relying on the other.

## 3. Raw, filesystem and reconstructed image distinctions

- **Raw backups:** bytes read from each eMMC partition/area, with SHA-256 manifests and remote/host checks. These are the authoritative preservation of the legacy bytes.
- **Validated filesystem backups:** `UDISK-live.tar` and `overlay-live.tar` were extracted and inspected on the workstation. They contain the human-recoverable printer configs, logs and custom overlay files. They are not journal-consistent point-in-time snapshots.
- **Reconstructed raw image:** the full user-area image was assembled from the GPT head, partitions 1–12 and GPT tail. GPT geometry, partition names/offsets and every partition hash were verified as slices of the reconstructed image, with 0 mismatches. This is a **raw eMMC reconstruction**, not a PhoenixSuit image.
- **Physically proven recovery:** **none**. No restore, boot test, FEL operation, flash or partition write was performed.

## 4. Can V1.11.04 be reconstructed as a recoverable official image?

**Not with Creality-supported tools as verified in Phase 1.**

1. The official Firmware Helper repository contains PhoenixSuit flashing tools and an official `t800-sonic_lcd_uart0-1.0.6.43.51.img`; it does not provide a V1.11.04 image or an image-packing/signing tool for a custom rootfs.
2. The official Creality download page lists the latest official stock package as 1.0.6.54.20; no V1.11.04 official recovery image was found there or in the Firmware Helper repository.
3. The V1.11.04 rootfs is a custom SquashFS image (built 2026-05-16), not the official stock rootfs. The device's A/B slots are custom and the U-Boot `swu_version` is a stale 1.0.6.43.51 value.
4. The custom partition set can be assembled into the verified raw eMMC image and preserved. Turning that into a PhoenixSuit-compatible `IMAGEWTY` image would require an Allwinner image-building/signing workflow that Creality's verified toolset does not document or provide. That workflow was not attempted.
5. A raw restore might be possible only through a lower-level, not-yet-supported FEL/eMMC write path. It is unproven and must not be treated as a supported recovery.

Accordingly, the legacy target is **preserved as raw backups and reconstructed raw image**, not as a proven official recovery image.

## 5. Legacy recovery decision tree

### A. Device still boots the custom system; a runtime/service is damaged

- Keep both custom slots untouched.
- Use the Candidate A private runtime's rollback/previous-release mechanism if the issue is in that runtime.
- Restore UDISK/overlay files only from the encrypted filesystem backups, after comparing hashes and checking the writable filesystem context.
- Do not invoke official stock recovery; that would replace the custom V1.11.04 target.

### B. Custom rootfs/boot slot is damaged, bootloader still works

- Do not overwrite the intact slot until the active-slot failure is understood.
- Raw restore of slot A or B requires a separately approved, documented low-level restore procedure.
- A future test would use a disposable or explicitly approved target; it is not authorized in Phase 1.
- If a stock recovery image is used instead, the result is **official stock**, not V1.11.04; retain the custom raw backups separately.

### C. Bootloader/boot area is damaged; device does not boot

- The official stock recovery route is the documented path (FEL/PhoenixSuit or official USB package with a booted system) and may wipe user data and replace the custom installation.
- Preserve legacy raw backups before considering it.
- Reconstructing the custom image from raw backups remains unsupported/unproven; no claim is made that the device can return to V1.11.04 after FEL recovery.

### D. UDISK/overlay filesystem damage only

- Treat the live raw UDISK/overlay images as crash snapshots (`needs_recovery`; e2fsck reported errors).
- Work on disposable copies first; run e2fsck/repair only on the copy; extract configs/logs and compare hashes.
- Do not run destructive fsck on a live device or on the only copy of a backup.
- Restore only the files/configs needed; keep the original encrypted backups immutable.

## 6. Required controls before any future restore

1. Explicit new owner approval and a maintenance window.
2. Confirmation that the encrypted Phase 1 key is available separately; decrypt/verify a disposable copy first.
3. Acceptance that the device may lose the custom V1.11.04 state during any stock recovery.
4. A tested, documented low-level restore procedure for raw images, if custom restoration is intended; currently none is claimed.
5. Verification that no stock recovery, firmware writer, `dd` restore or bootloader command is run accidentally against the device during decision-making.

## 7. Future SonicPad Revival target

The future Revival release is a separate target under Candidate A. It must not overwrite the legacy raw backups, the stock official resources or the current A/B custom rootfs. A future release should be tested first in the approved disposable/physical test gates; no persistent installation or service cutover occurred in Phase 1.
