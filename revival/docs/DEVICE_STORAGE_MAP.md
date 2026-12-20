# Device Storage Map

**Date:** 2026-12-20  
**Phase:** 1 — complete device preservation  
**Acquisition mode:** read-only; no files were written on the SonicPad.  
**Evidence:** `/proc`/sysfs inventory, U-Boot environment, local GPT validation of the reconstructed user-area image, and the Phase 1 backup manifests.

## 1. Physical storage

The SonicPad exposes one eMMC device. No SD card or USB mass-storage device appeared in `/proc/partitions`.

| Device | Role | Capacity | Status |
|---|---|---:|---|
| `mmcblk0` | eMMC user area, GPT with 12 partitions | 15,273,600 × 512 B = **7,820,083,200 B** (7.28 GiB) | Captured; reconstructed image validated |
| `mmcblk0boot0` | eMMC hardware boot partition 1 | 8,192 × 512 B = **4,194,304 B** (4 MiB) | Captured; all zero bytes |
| `mmcblk0boot1` | eMMC hardware boot partition 2 | **4,194,304 B** | Captured; all zero bytes |
| `mmcblk0rpmb` | eMMC RPMB partition | **4,194,304 B** | Read returned `EIO` (`Errno 5`); **not captured** |

eMMC model: `DG4008`; eMMC health attributes read: `pre_eol_info=0x01`, `life_time=0x01 0x01` (normal / 0–10% lifetime used). No `mmc0` eMMC I/O errors appeared during the capture. The repeated `sunxi-mmc sdc1` errors in `dmesg` belong to the separate SDIO/Wi-Fi path, not the eMMC.

## 2. GPT and partition geometry

The reconstructed user-area image is accepted as GPT by `fdisk`/`sfdisk` and `file`; the primary and backup GPT tables agree with the sysfs offsets.

- GPT disk identifier: `AB6F3888-569A-4926-9668-80941DCB40BC`
- First usable LBA: `41984` (byte `21,495,808`)
- Last usable LBA: `15273566` (byte `7,820,066,303`)
- User-area padding: 0–41,983 sectors before partition 1; 33 sectors after partition 12

All 12 GPT entries use type `EBD0A0A2-B9E5-4433-87C0-68B6B72699C7` (Microsoft basic data). The partition names and byte geometry are:

| # | GPT name | Start sector | End sector | Sectors | Byte offset | Byte length |
|---:|---|---:|---:|---:|---:|---:|
| 1 | `boot-resource` | 41,984 | 46,079 | 4,096 | 21,495,808 | 2,097,152 |
| 2 | `boot-resource1` | 46,080 | 50,175 | 4,096 | 23,592,960 | 2,097,152 |
| 3 | `env` | 50,176 | 51,199 | 1,024 | 25,690,112 | 524,288 |
| 4 | `env-redund` | 51,200 | 52,223 | 1,024 | 26,214,400 | 524,288 |
| 5 | `bootA` | 52,224 | 82,943 | 30,720 | 26,738,688 | 15,728,640 |
| 6 | `bootB` | 82,944 | 113,663 | 30,720 | 42,467,328 | 15,728,640 |
| 7 | `rootfsA` | 113,664 | 1,162,239 | 1,048,576 | 58,195,968 | 536,870,912 |
| 8 | `rootfsB` | 1,162,240 | 2,210,815 | 1,048,576 | 595,066,880 | 536,870,912 |
| 9 | `rootfs_data` | 2,210,816 | 2,825,215 | 614,400 | 1,131,937,792 | 314,572,800 |
| 10 | `private` | 2,825,216 | 2,826,239 | 1,024 | 1,446,510,592 | 524,288 |
| 11 | `pstore` | 2,826,240 | 2,828,287 | 2,048 | 1,447,034,880 | 1,048,576 |
| 12 | `UDISK` | 2,828,288 | 15,273,566 | 12,445,279 | 1,448,083,456 | 6,371,982,848 |

The reconstructed user-area image SHA-256 is `01b7be9acfe608c742c8b0e0673622e74503bc0daed5e9eaf07eab3ccedc78d1`. The partition images are individually retained and were verified again as slices of this image with **0 mismatches**.

## 3. Filesystems and content roles

| Partition | FS / format | Mount / role | Active slot | Captured hash notes |
|---|---|---|---|---|
| 1 `boot-resource` | FAT16, label `Volumn` | boot resources; not mounted | — | Raw image; `file` identifies FAT16; FAT header total-sector value exceeds the 2 MiB partition, so `fsck.vfat` cannot validate it as a normal mounted FS |
| 2 `boot-resource1` | FAT16, label `Volumn` | alternate boot resources; not mounted | — | Raw image; differs from partition 1 |
| 3 `env` | U-Boot environment | bootloader environment; not mounted | — | Raw; parses through `fw_printenv`; identical to partition 4 |
| 4 `env-redund` | U-Boot environment | redundant environment; not mounted | — | Identical hash to partition 3 |
| 5 `bootA` | Android boot image (kernel + ramdisk) | active boot image | **active** | SHA-256 `84eeb658…`; identical to partition 6 |
| 6 `bootB` | Android boot image (kernel + ramdisk) | inactive boot image | inactive | SHA-256 `84eeb658…`; identical to partition 5 |
| 7 `rootfsA` | SquashFS 4.0, gzip, 256 KiB blocks | `/rom`, read-only lower root | **active** | Custom image; 435,501,956 B FS, 34,218 inodes, built 2026-05-16; SHA-256 `71341330…`; identical to partition 8 |
| 8 `rootfsB` | SquashFS 4.0, gzip, 256 KiB blocks | inactive rootfs | inactive | Identical custom image and hash to partition 7 |
| 9 `rootfs_data` | ext4 | `/overlay`; overlay upper/work | — | Live snapshot; `needs_recovery` and orphan/inode-count errors; SHA-256 `1239cc05…` |
| 10 `private` | raw data | private metadata | — | All zero bytes; SHA-256 `07854d2f…` |
| 11 `pstore` | raw pstore | `/sys/fs/pstore` | — | Contains kernel log data; SHA-256 `0d1144e8…` |
| 12 `UDISK` | ext4 | `/mnt/UDISK` | — | Live snapshot; `needs_recovery`; SHA-256 `aae99eb6…`; gzip stream SHA-256 `cf25403e…` |

Both `rootfsA` and `rootfsB` are the same custom image. Both `bootA` and `bootB` are the same boot image. This is **mirrored A/B redundancy, not an independent stock fallback slot**.

The eMMC hardware boot partitions `boot0`/`boot1` are all zero. The eMMC RPMB read is hardware-protected and failed with `EIO`. `mmcblk0p10` is all zero; `mmcblk0p11` contains a pstore crash/log snapshot.

## 4. Active boot configuration

The two environment copies both report:

- `boot_partition=bootA`
- `root_partition=rootfsA`
- `swu_version=1.0.6.43.51`
- no pending `swu_mode`, `swu_software`, `swu_param` or `swu_next`
- `bootcmd=run setargs_nand boot_normal`; `boot_normal=sunxi_flash read 45000000 ${boot_partition};bootm 45000000`
- kernel command line: `root=/dev/mmcblk0p7 rootwait init=/sbin/init ... partitions=boot-resource@mmcblk0p1:...:UDISK@mmcblk0p12 ... gpt=1`

Thus **slot A is active** and the mirrored custom slot B is inactive. No official stock rootfs or boot image is installed in either slot.

## 5. Persistent application data

- `/mnt/UDISK` (partition 12, 6.37 GB): Creality UI data/configuration, printer configs and logs, `.crealityprint`, uploaded/test STL data. It uses only about 37 MiB; the remainder is free ext4 blocks.
- `/overlay` (partition 9, 300 MiB): overlay upper/work for the custom rootfs, including custom `/usr/share/klipper`, `/usr/share/moonraker`, `/root/printer_data`, network config, caches and runtime state.
- `/sys/fs/pstore` (partition 11, 1 MiB): persistent kernel logs.
- `/rom` (partition 7, 512 MiB): read-only lower root; custom V1.11.04 SquashFS.
- The current custom installation reports `current_no: V1.11.04` in `/mnt/UDISK/.crealityprint/config.yaml` and inside the rootfs image. Its Klipper checkout is `4cc47cf5` (`v0.13.0-656-g4cc47cf5`) and its Moonraker checkout is `9008485` (`v0.10.0-20`).
- `/etc/openwrt_release` identifies the base as `tina.yekaifeng.20231228.071304`, `Neptune`, `3.5.1`; `/etc/openwrt_version` is `3.5.1`.

## 6. Important limits

1. The RPMB partition was not readable through the normal block-device read path (`EIO`). RPMB/device-bound key material is therefore **not** included in the backup; its access or recovery requires a separate vendor-specific procedure.
2. `rootfs_data` and `UDISK` are live ext4 filesystems. Their raw images show `needs_recovery`; a journal-consistent, crash-consistent snapshot cannot be guaranteed while stock services and the UI are running. This needs a future maintenance window if strict consistency is required.
3. The two A/B rootfs slots are identical custom images; there is no untouched stock slot on the device.
4. The GPT partition type GUIDs are generic basic-data entries; the names and Allwinner layout carry the actual boot role.
