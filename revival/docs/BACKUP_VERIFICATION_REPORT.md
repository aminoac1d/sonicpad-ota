# Backup Verification Report

**Date:** 2026-12-20  
**Phase:** 1 — preservation and recovery engineering  
**Verdict:** read-only acquisition, structural validation and encrypted-vault decryption/restoration checks **PASS** for the captured evidence; RPMB is an explicit unreadable exception.  
**Important:** no device restoration, flashing, boot test, FEL operation, reboot or printer command was performed.

## 1. Scope and workstation preparation

- Device: one SonicPad eMMC; no SD card or USB mass-storage device was present in `/proc/partitions`.
- Workstation storage was checked before acquisition: H: had approximately **2,407 GiB free**; the WSL root volume had approximately **795 GiB free**. The final encrypted vault is about **1.6 GiB**.
- Acquisition was read-only and streamed directly to workstation files. **No backup file was created on the SonicPad.**
- Transfers were host-rate-limited to at most **2.5 MiB/s**. Raw chunk transfers ran at approximately **0.95–1.07 MiB/s**; the UDISK gzip stream ran at approximately **0.68 MiB/s compressed** (about 20.5 MiB/s of raw source data). The transfer tool used 64 MiB chunks for raw partitions to avoid long-lived streams.
- Device health was polled during acquisition (135 probes between 2026-12-20 03:41 and 04:51 CET): maximum 1-minute load **2.02**, minimum `MemAvailable` **1,396,460 kB**, **zero** `mmc0`/eMMC I/O errors, and eMMC attributes `life_time=0x01 0x01`, `pre_eol_info=0x01`. The repeated `sunxi-mmc sdc1` messages are the separate SDIO/Wi-Fi path.
- Operational note: an initial single full-device gzip stream stalled after approximately 476 MiB compressed. It was aborted read-only; its incomplete temporary stream was excluded from the backup and removed. The final evidence is the complete chunked raw partition set plus the compressed UDISK stream.

## 2. Acquired raw evidence

The authoritative raw evidence is the GPT head, 12 partition images and GPT tail, with the exact geometry and offsets in [DEVICE_STORAGE_MAP.md](DEVICE_STORAGE_MAP.md).

| Evidence | Bytes | Source SHA-256 | Notes |
|---|---:|---|---|
| GPT head (0–21,495,807) | 21,495,808 | `5d1f2fc6d0656b59ec4086fb6b524e892ee69c78061865bb9ffa121fe3cdf23f` | Contains primary GPT and pre-partition boot region |
| `boot-resource` p1 | 2,097,152 | `e7c5753bb7d929017a154e062acbcf6579bef0cfa4cc376c030714954dacb13c` | FAT16 |
| `boot-resource1` p2 | 2,097,152 | `49dee448f642963f2d4cab8479ad2f57f3629a2cfaadaf5140b7c3d6709f8d71` | FAT16; differs from p1 |
| `env` p3 | 524,288 | `b8a1f713841fbe96ac428adaaade5b6c11fd187b60058da6547a14d9bd99b1f0` | U-Boot environment |
| `env-redund` p4 | 524,288 | `b8a1f713841fbe96ac428adaaade5b6c11fd187b60058da6547a14d9bd99b1f0` | Identical redundant copy |
| `bootA` p5 | 15,728,640 | `84eeb658e208ac823ae41c4bdca4468023f6b9a060156e59808bdb0500bd354d` | Android boot image; active |
| `bootB` p6 | 15,728,640 | `84eeb658e208ac823ae41c4bdca4468023f6b9a060156e59808bdb0500bd354d` | Identical inactive image |
| `rootfsA` p7 | 536,870,912 | `71341330b45102908ab219228a6e60eced9b21dcba163336f642ecc98af3d9b6` | Custom SquashFS; active |
| `rootfsB` p8 | 536,870,912 | `71341330b45102908ab219228a6e60eced9b21dcba163336f642ecc98af3d9b6` | Identical inactive custom image |
| `rootfs_data` p9 | 314,572,800 | `1239cc055e848d164d81c8890479986884fb06fb4dcd369fa849f85cba54d7bc` | Live ext4 overlay snapshot |
| `private` p10 | 524,288 | `07854d2fef297a06ba81685e660c332de36d5d18d546927d30daad6d7fda1541` | All zero bytes |
| `pstore` p11 | 1,048,576 | `0d1144e89e1daa7a0f7b3e172ce4fb508cc86820640b2f6d4a69e3cce59c8106` | Contains pstore kernel logs |
| `UDISK` p12 | 6,371,982,848 | `aae99eb6ace97430c775e36f882938294da50b5a6285c5fb578f135b75e87662` | Live ext4 snapshot; gzip SHA-256 `cf25403e4557cf8738874f2fe4e0d51d9f0f739c276b8dff2a5e48a337c82960` |
| GPT tail | 16,896 | `743e056847af3f815b44ec3805ad1b414646851381b065169a8248291e3ff83d` | Backup GPT |
| `mmcblk0boot0` | 4,194,304 | `bb9f8df61474d25e71fa00722318cd387396ca1736605e1248821cc0de3d3af8` | All zero bytes |
| `mmcblk0boot1` | 4,194,304 | `bb9f8df61474d25e71fa00722318cd387396ca1736605e1248821cc0de3d3af8` | All zero bytes |
| `mmcblk0rpmb` | 4,194,304 | — | Normal read returned `EIO` (`Errno 5`); **not captured** |

Every chunk was independently hashed remotely and locally. The UDISK stream's remote raw hash matched its locally decompressed raw hash. The reconstructed raw image was later verified as a slice-by-slice concatenation of the GPT head, partitions 1–12 and GPT tail with **zero mismatches**.

### Reconstructed full user-area image

- Size: **7,820,083,200 bytes**
- SHA-256: `01b7be9acfe608c742c8b0e0673622e74503bc0daed5e9eaf07eab3ccedc78d1`
- Validation: `fdisk` and `sfdisk` accept the GPT; 12 entries match the sysfs starts/sizes; all partition-slice hashes match the individual backups.
- Retention: the reconstructed image was a verification artifact. It is **not separately retained**; the encrypted GPT head, 12 partition images and GPT tail reconstruct it byte-for-byte. The full raw image is not an official PhoenixSuit image.

## 3. Structural and filesystem validation

- **rootfsA/rootfsB:** both are valid SquashFS 4.0, gzip-compressed, 256 KiB block filesystems (435,501,956 bytes, 34,218 inodes, created 2026-05-16). Their embedded `/mnt/UDISK/.crealityprint/config.yaml` identifies `V1.11.04`; the base release label is `tina.yekaifeng.20231228.071304` / `3.5.1`.
- **`rootfs_data`:** ext4 UUID `93b6f686-ef43-40c3-a55f-f4d0318b86f7`; `e2fsck -fn` reports `needs_recovery`, orphaned inodes and free-count/bitmap differences. The raw snapshot is preserved; it is **not** a clean crash-consistent filesystem.
- **`UDISK`:** ext4 UUID `92e76699-e211-4e57-99dd-2cf01ea560d0`; `e2fsck -fn` reports `needs_recovery` and free-count differences. `debugfs` lists the expected printer/user directories. The raw snapshot is preserved; it is **not** a clean crash-consistent filesystem.
- **`boot-resource`/`boot-resource1`:** identified as FAT16; `file` reports 16,384 sectors while the partition is 4,096 sectors, and `fsck.vfat -n` cannot read the final declared sector. They are preserved as raw boot-resource images rather than treated as mountable filesystems.
- **`bootA`/`bootB`:** valid Android boot-image headers (kernel/ramdisk, page size 2048). The two images are byte-identical.
- **`env`/`env-redund`:** byte-identical U-Boot environments; `fw_printenv` reads the active values correctly.
- **`private`:** all zero bytes.
- **`pstore`:** raw pstore data with non-zero kernel log content.
- **`boot0`/`boot1`:** all zero bytes; retained as evidence.
- **RPMB:** read failure; not captured. No claim is made about its contents or recoverability.

## 4. File-level backups

| Archive | Bytes | SHA-256 | Validation |
|---|---:|---|---|
| `UDISK-live.tar` | 25,147,392 | `a24d08060b71ee0a7a724eda8b2bfcb1d53d7caf7089f3bbd5eca24c3db2c271` | Extracted offline: 235 files; `printer_config/printer.cfg` restored and matched the captured configuration |
| `overlay-live.tar` | 21,070,336 | `f9468bf26854b1484dffc0484cd939abd3054d871c1635d838f1b625ee2421d4` | Extracted offline: 157 files; two live Unix sockets were skipped with tar warnings, as expected |
| `device-metadata.tar.gz` | 50,712 | `3ab321612942aa2de16280bf67374b453765a9d8959e148ee48937bde6999d8d` | Contains inventory, environment, printer-config/log extracts, health/transfer logs and manifests |

The file archives are **live-consistency backups**, not frozen snapshots. The UDISK and overlay raw images remain the authoritative filesystem state; the tars are the human-restorable file-level copies.

## 5. Encryption and decryption verification

- Algorithm: GPG symmetric **AES-256**; the recovery key is a separate `phase1-backup-passphrase.txt` file in a separate key directory. The key was never stored inside the vault. Key-file SHA-256: `08f83262fbe2bfd2fc2ae8629d368d64f4e8be761dc8386053771ab3044ca2c8`.
- Vault: **20 encrypted files**, 1,634.2 MiB total; SHA-256 manifest recorded in `vault-sha256.txt` and `vault-manifest.json`.
- Every encrypted partition, boot area, GPT piece, tar archive and metadata archive was decrypted on the workstation. All decryption hashes matched the plaintext acquisition hashes, including:
  - all 12 partition images and the GPT head/tail;
  - the UDISK gzip archive: decrypted compressed hash `cf2540…`, decompressed raw hash `aae99e…`;
  - both file tars and the metadata archive;
  - the final read-only-state snapshot.
- Restoring the encrypted UDISK tar on the workstation reproduced `printer_config/printer.cfg` with the same SHA-256 as the captured configuration (`30d5643ba62abb67a7db59b2340fd386b40252347dda494854ffb2b9a930e182`). The overlay tar restored 157 files; the metadata archive restored 113 files.
- The final encrypted archives were created with new names; no existing backup was overwritten. The original acquisition plaintext was excluded from the final vault after verification.

## 6. Live consistency limitations

Strict point-in-time consistency was not possible without stopping stock services or remounting filesystems; that was outside Phase 1.

The following mutable state is not guaranteed to be captured consistently by the raw ext4 snapshots or file tars:

- Moonraker database/history and current API/service state;
- UDISK logs, UI time/statistics, `.crealityprint` counters and print-history updates;
- Klipper logs and current printer/MCU state;
- overlay upper/work contents and live sockets;
- U-Boot/pstore runtime updates (pstore was captured while active).

The ext4 `needs_recovery` findings are expected evidence of this limitation. A future maintenance window with services stopped or filesystems remounted read-only would be required for a stricter snapshot.

## 7. Official recovery verification

- Official Firmware Helper commit `9c1c1c7be95885f630e5030a27dbbad3c62f29e0` was cloned and its 19 files hashed.
- Official `t800-sonic_lcd_uart0-1.0.6.43.51` 10-volume archive passed 7-Zip integrity; extracted `.img` SHA-256 `d9247da6653d2f2e5af3082d65d5a88d24b6ef8e07ce63f5a11f0d0de924cef7` (921,485,312 bytes).
- Official PhoenixSuit Windows V1.10 and macOS T800 tool archives passed 7-Zip integrity; their hashes are recorded in [STOCK_RECOVERY_GUIDE.md](STOCK_RECOVERY_GUIDE.md).
- Official latest stock RAR `Creality_Sonic_Pad_V1.0.6.54.20.rar` passed 7-Zip integrity (SHA-256 `c3fe60…`); its kernel/rootfs/U-Boot and `.swu` hashes are recorded in the stock guide.
- No official V1.11.04 recovery image was found. The custom V1.11.04 installation is a raw-backup target, not a Creality-supported recovery image.
- Official resources were structurally/archived verified only; **no physical stock recovery was attempted**.

## 8. Reproduction tools

The sanitized tools are in `tools/` on the preservation branch:

- `c3_phase1_run_remote.py` — send a read-only shell script over SSH; password comes from an environment variable.
- `c3_phase1_acquire.py` — bounded-rate raw or gzip-stream acquisition with remote/host SHA-256 checks and health polling.
- `c3_phase1_acquire_chunks.py` — chunked raw acquisition with per-chunk remote hashes and watchdog timeouts.
- `c3_phase1_stream_command.py` — stream a read-only remote command (for example a tar) to a local binary file with a separate stderr log.
- `c3_phase1_reconstruct_full.py` — concatenate the validated GPT head, partitions and tail into the full user-area image; it refuses to overwrite an existing output.
- `c3_phase1_encrypt.py` — GPG symmetric AES-256 encryption with a separate passphrase file and no overwrite. On Windows, use the WSL/Linux GPG implementation because the bundled Git GPG agent may report an agent error.

Device-specific sizes, offsets and hashes are documented in the storage map and manifests; credentials and the recovery key are supplied from the environment or a separate key file and are never committed.

## 9. Final conclusion

**Preservation:** complete for all readable eMMC user-area partitions, boot resources, redundant environment, A/B boot/root images, overlay, UDISK, private/pstore, GPT padding and file-level printer data. RPMB is the one explicit unreadable exception.

**Recovery readiness:** raw images, filesystem copies, encrypted originals and workstation decryption/restoration checks are verified. Recovery remains **unproven on the physical device**; no restore or flash has occurred. A future restore requires a separate approval and a documented, tested procedure.
