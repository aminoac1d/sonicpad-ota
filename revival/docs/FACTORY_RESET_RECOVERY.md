# SonicPad Revival — Phase 0C-3 Factory Reset and Recovery Strategy

**Date:** 2026-12-19  
**Scope:** How the modern runtime behaves across SonicPad factory reset/recovery, and whether the compressed runtime can be carried in firmware.  
**Related:** [RUNTIME_LIFECYCLE_DESIGN.md](RUNTIME_LIFECYCLE_DESIGN.md), [PHASE0C3_HARDENING_REPORT.md](PHASE0C3_HARDENING_REPORT.md), [PHYSICAL_TEST_PLAN.md](PHYSICAL_TEST_PLAN.md).

## 1. Vendor reset behavior (read from official 54.20 rootfs)

Evidence: [vendor-recovery.sh.txt](../artifacts/phase0c3/vendor-recovery.sh.txt), [vendor-port-mapping.txt](../artifacts/phase0c3/vendor-port-mapping.txt), [device-partitions.txt](../artifacts/phase0c3/device-partitions.txt).

The stock recovery script implements:

- `recovery.sh all`: `rm -rf /mnt/UDISK/*` followed by `rm -rf /overlay/*`.
- `recovery.sh part`: deletes `/overlay/*` and preserves UDISK.

Therefore:

- A runtime installed under `/mnt/UDISK/sonicpad-runtime` **does not survive `recovery.sh all`**.
- `/overlay` (`rootfs_data`) is also wiped by both practical reset paths and cannot be treated as recovery storage.
- `/rom` is the read-only squashfs rootfs and is the only large storage that survives; only a firmware image change can place files there.
- The stock recovery `all` path removes UDISK printer configuration/logs too; this is full-reset semantics, not an in-place runtime repair.

## 2. Partition facts

Read-only device evidence (`/proc/partitions`):

| Partition | Size | Notes |
|---|---:|---|
| `mmcblk0p7` rootfsA | 524,288 KiB = **512 MiB** | active root slot |
| `mmcblk0p8` rootfsB | 524,288 KiB = **512 MiB** | alternate root slot |
| `mmcblk0p9` rootfs_data | 307,200 KiB = **300 MiB** | `/overlay`, wiped by reset |
| `mmcblk0p12` UDISK | 6,222,639 KiB ≈ **5.93 GiB** | runtime/config placement; wiped by `recovery.sh all` |
| `mmcblk0p5`/`p6` bootA/B | 15,360 KiB = 15 MiB each | vendor boot partition |

The official 54.20 rootfs squashfs image is 410,789,300 bytes (~391.76 MiB), gzip-compressed with 256 KiB blocks. The rootfs partitions are 512 MiB each, leaving about 120.2 MiB of raw partition headroom for a larger rootfs image. `df` reports 415.5 MiB of filesystem data because it reports the squashfs logical filesystem size, not the compressed image file size; `/rom` is 100% used.

## 3. Compressed-runtime fit experiment

The experiment uses the extracted official 54.20 rootfs (1.4 GiB, 30,901 inodes) and builds squashfs images with the vendor settings (`-comp gzip -b 262144`):

- **base**: untouched hardlink clone of the extracted rootfs.
- **replace**: clone with vendor `/usr/share/klipper` (175 MiB), `/usr/share/klippy-env` (17 MiB), `/usr/share/moonraker` (2 MiB) and `/usr/share/moonraker-env` (15 MiB) removed, and a compressed Phase 0C-3 runtime archive placed at `/usr/share/sonicpad-runtime/runtime.tar.gz`.

Script: [tools/c3_rootfs_fit_test.sh](../tools/c3_rootfs_fit_test.sh). The script name `rootfs-fit` is intentional; no flashing or device writes are involved. Actual measured results are recorded in [fit-results.json](../artifacts/phase0c3/rootfs-fit/fit-results.json).

| Image | Measured squashfs size | Partition limit | Headroom | Fits? |
|---|---:|---:|---:|---|
| Official 54.20 rootfs (reference) | 410,789,300 B (391.76 MiB) | 536,870,912 B (512 MiB) | 126,081,612 B (~120.2 MiB) | yes (original) |
| Rebuilt baseline clone | 410,796,032 B (391.77 MiB) | 536,870,912 B | 126,074,880 B (~120.2 MiB) | yes |
| Replacement clone: vendor Klipper/Moonraker components removed + C3 runtime archive added | **461,590,528 B (440.21 MiB)** | 536,870,912 B | **75,280,384 B (~71.8 MiB)** | **yes** |

The rebuilt baseline is within 6.7 KiB of the official image, which validates the
measurement setup. Even after adding the compressed C3 runtime archive, the
replacement rootfs remains about **71.8 MiB below the 512 MiB partition limit**.
The added compressed runtime archive is 74 MiB; vendor Klipper/Moonraker
components removed from the replacement comprise about 209 MiB uncompressed.
The result is a measured size-feasibility result, not a boot test of a modified
firmware image.

The calculation does not assume UDISK survives; it asks whether a **seed** can live in `/rom` so that a later restore does not depend on UDISK or an external network. Building the rootfs image is only a size experiment; it is **not a flashable firmware release** in this phase. No boot slot switch, SWU signature, image chain or flashing path has been produced or validated.

## 4. Recovery strategy

### 4.1 Recommended target design: firmware seed + UDISK active runtime

1. Keep the active, updatable runtime on UDISK in the versioned layout from [RUNTIME_LIFECYCLE_DESIGN.md](RUNTIME_LIFECYCLE_DESIGN.md).
2. In a future firmware image, place a **compressed runtime seed** in `/rom` (for example `/usr/share/sonicpad-runtime/runtime.tar.gz`), replacing the vendor Klipper/Moonraker Python environments only after a separate firmware-change review. Leave the rest of the vendor rootfs and all drivers/UI untouched.
3. Add a small, offline restore helper that:
   - verifies the seed SHA-256;
   - extracts it to `/mnt/UDISK/sonicpad-runtime/releases/<seed-version>` using the lifecycle install/activate procedure;
   - restores/creates only the modern runtime configuration defaults; and
   - never touches stock printer configuration unless the operator explicitly requests that.
4. A future firmware update can refresh the seed; runtime updates after reset can still be applied independently on UDISK. After a factory reset the device falls back to the known firmware-seed version, not to an arbitrary network download.
5. The seed must contain the matching private guard/sitecustomize, Klipper/Moonraker releases, dictionary and Python packages. It must be verified before use; corrupted seeds must fail closed.

This design is **not yet installed**. It requires a rebuild of the rootfs/SWU and a separately approved firmware-deployment phase. The rootfs fit experiment is the feasibility gate for that design.

### 4.2 Fallback: external offline bundle

If embedding the seed is not approved, keep the compressed runtime bundle and SHA-256 on an external trusted medium or host and reinstall it after reset. This is simpler and avoids firmware modification, but recovery is manual and depends on retaining the medium. It is not automatic.

### 4.3 Explicitly rejected postures

- **Do not rely on UDISK alone.** `recovery.sh all` wipes it.
- **Do not rely on `/overlay`.** Both `part` and `all` reset paths remove it.
- **Do not place the only copy in a network service.** The behavior must work offline after a factory reset.
- **Do not use stock recovery `all` as a normal update mechanism.** It is intentionally destructive.

## 5. Configuration and data recovery

- Modern runtime user configuration belongs under the lifecycle `config/` directory and should be backed up separately when the operator wants to preserve it across a full reset.
- Stock vendor printer configuration and logs under `/mnt/UDISK/printer_config*` are outside the lifecycle and are erased by `recovery.sh all`. The modern runtime must not silently modify or restore them.
- The physical test plan never invokes recovery, never flashes, and never deletes stock configuration.

## 6. Remaining checks

1. Complete the actual squashfs fit measurement and check both baseline and replacement images against the 512 MiB partition limit.
2. Validate the seed helper in a non-flashed sandbox, including corrupted-seed and insufficient-space cases.
3. Validate a complete SWU image construction and signature chain only in a later firmware phase; not part of Phase 0C-3.
4. Confirm that a future recovery helper does not depend on the wiped UDISK for its own code or configuration.
