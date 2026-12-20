# Stock Recovery Guide

**Date:** 2026-12-20  
**Phase 1 status:** resources obtained and structurally verified; **no recovery or flashing was attempted**.  
**Important:** The SonicPad currently has the custom V1.11.04 rootfs in **both** A/B slots. Reverting to official stock will replace the legacy custom installation. Preserve and verify the Phase 1 legacy backups first.

## 1. Official resources verified

### Official Firmware Helper / PhoenixSuit recovery

- Repository: [CrealityOfficial/Creality_Sonic_Pad_Firmware](https://github.com/CrealityOfficial/Creality_Sonic_Pad_Firmware)
- Verified commit: `9c1c1c7be95885f630e5030a27dbbad3c62f29e0` (2023-05-15; commit author/committer CrealityTech)
- Repository state: 19 files, about 892.6 MiB; the `LICENSE`, README, documentation, PhoenixSuit tools and the recovery image are present.
- Recovery image archive: `t800-sonic_lcd_uart0-1.0.6.43.51.z01` … `.z09` + `.zip`, 10-volume zip.
- Extracted image: `t800-sonic_lcd_uart0-1.0.6.43.51.img`
  - Size: **921,485,312 bytes**
  - SHA-256: `d9247da6653d2f2e5af3082d65d5a88d24b6ef8e07ce63f5a11f0d0de924cef7`
  - Format: Allwinner `IMAGEWTY`/PhoenixSuit image (not a raw eMMC image)
  - Archive test: 7-Zip `t` reported **Everything is Ok**; 7z also listed the single `.img` member with size 921,485,312 bytes.
- PhoenixSuit Windows tool: `tools/PhoenixSuit_Windows_V1.10.zip`
  - Archive test: **Everything is Ok** (161 files)
  - SHA-256: `8fcfea45999591430620e65b8970cf279a0ae5e594aab586084268b5d90145b8`
- PhoenixSuit macOS tool: `tools/PhoenixSuit_MacOS_T800.zip`
  - Archive test: **Everything is Ok** (19 files)
  - SHA-256: `6afbf4d85e6b964c17ab99dc194161b11551ee71d00853825afff37a7bd0550e`
- Official English documentation was extracted and read:
  - Windows burning tutorial V1.1
  - macOS burning tutorial V1.3
  - Ubuntu burning tutorial V1.1
- The Ubuntu documentation refers to a Linux `LiveSuitV306` tool; the repository's `tools/` tree does not contain that Linux archive. It was not obtained or verified through the official repository.

### Official latest stock package

- Official download page: [Creality Sonic Pad download center](https://www.creality.com/download/creality-sonic-pad)
- The page listed **Creality_Sonic_Pad_V1.0.6.54.20** (Jan 22, 2024) as the current firmware at verification time.
- Archived package: `Creality_Sonic_Pad_V1.0.6.54.20.rar`
  - Official CDN source used: `https://file2-cdn.creality.com/file/5f660552e717ee8e257a04682b764321/Creality_Sonic_Pad_V1.0.6.54.20.rar`
  - Size: **407,166,234 bytes**
  - SHA-256: `c3fe60aba85ce73b6cfcd98380608097932cafa54b8819fa40366fe21ab41293`
  - Archive test: **Everything is Ok**
- Package contents:
  - `t800-sonic_lcd-ab_1.0.6.54.20.swu` — 422,900,224 bytes, SHA-256 `b8ea88e42435a621a3a238d4cfadd4c6fd22ad0ba3b0d503cff7b1a79867db76`
  - `swu/kernel` — 10,969,088 bytes, SHA-256 `f2c44754c5ebe646f490d2084596ad8ce757bedaa8e83b33735e809fd91f54f9`
  - `swu/rootfs` — 410,910,720 bytes, SHA-256 `babb3ce408f3b69042ab65630cee0b2d8020de1f1d73cb74303196ca1bc4b95d`
  - `swu/uboot` — 1,015,808 bytes, SHA-256 `75cafea0a6ad175bbda7cf9521634460adc5a3dee107f91dfba4e780f6fa4b8e`
  - `swu/sw-description` describes updating the inactive `bootB`/`rootfsB` (or A) slot plus U-Boot and the boot environment; it is a **USB/UI update package**, not a PhoenixSuit recovery image.
- No official **V1.11.04** recovery image or update package was found on that page or in the Firmware Helper repository. The device's V1.11.04 is a custom rootfs/installation, not an official Creality recovery artifact.

## 2. Official restoration procedures (documented, not executed)

### Windows PhoenixSuit path (official Firmware Helper)

From the official Windows burning tutorial:

1. Power the SonicPad off.
2. Connect a USB-A-to-USB-A cable to the **CAM** port.
3. Hold the **FEL** button, then power on to enter burning mode.
4. On first use, install the Windows driver from the `Drivers` folder inside the PhoenixSuit package using Device Manager.
5. Open PhoenixSuit, select the official `.img`, connect/enter burning mode, and confirm the burn.
6. The device restarts automatically after “Burning is successful”.

### macOS PhoenixSuit path (official Firmware Helper)

From the official macOS burning tutorial:

1. Unzip `PhoenixSuit_MacOS_T800.zip`.
2. Enter FEL/burning mode with the USB-A-to-USB-A cable on CAM.
3. Run `./phoenixsuit t800-sonic_lcd_uart0_1.0.6.*.img` from the tool directory.
4. Wait for “progress 100% Burn Finish”; the device restarts.

The tutorial requires **image version 1.0.6.48.55 or later** for macOS burning. The official recovery image available in the Firmware Helper repository is **1.0.6.43.51**; therefore do not assume that image is macOS-burnable. The Windows tool and image pair is the directly documented pair for that image. The macOS tutorial also notes the format command `./phoenixsuit …img c` for clearing user data; that is a destructive recovery operation.

### Ubuntu path

The official Ubuntu tutorial names `LiveSuitV306_For_Linux64.zip`/Linux32 plus the same image and FEL/USB mode. Those Linux tool archives were not present in the verified Firmware Helper repository. No Linux tool was downloaded from an unofficial mirror or accepted as verified.

### Official latest USB update path

For the latest official stock image:

1. Unzip the official RAR and place `config.ini` and the `.swu` in the root of a USB drive.
2. Insert it into a booted SonicPad and follow the UI update prompt.
3. The SWU metadata writes the inactive slot and updates U-Boot/boot variables; the UI performs the reboot.

This is not a recovery image for a non-booting device. It also is not a path to the custom V1.11.04 installation.

## 3. Recovery target and safety boundary

- **Stock baseline target:** the official 1.0.6.54.20 package (latest stock) and the official 1.0.6.43.51 Firmware Helper image (PhoenixSuit recovery). Both are preserved privately and hash-verified.
- **Current custom target:** a separate raw eMMC backup of the V1.11.04 custom A/B slots, overlay and UDISK; see [LEGACY_RECOVERY_PLAN.md](LEGACY_RECOVERY_PLAN.md).
- **Effect of stock recovery:** the macOS tutorial documents the `…img c` format path as clearing all user data; the Windows tutorial does not include a separate pre-burn backup section. Either way, stock recovery must be treated as replacing the custom installation and potentially clearing user data. Do not run either path while the custom installation is still the recovery target.
- **Proof status:** archive integrity and image hash are verified; **physical recovery is not proven**. No FEL entry, tool execution, burn, boot test or restore was attempted.
- **Required before any future stock recovery:** explicit approval, verified legacy backup, connected power/USB, documented maintenance window, and acceptance that the custom A/B installation will be replaced.
