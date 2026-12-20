# Legacy Feature Regression Report

**Date:** 2026-12-20  
**Feature:** `Other Settings → Printer Firmware Tools → Motherboard Firmware Compile → Generate → Export`  
**Target under test:** Ender-3 S1 Plus, STM32F401, 64 KiB bootloader, USART1 PA10/PA9, 250000 baud.  
**Scope:** offline/read-only evidence; no physical flashing, printer command, device write or service change.

## 1. Definitive verdict

| Question | Verdict |
|---|---|
| Are the original visible UI controls still present in custom V1.11.04? | **Yes.** The frontend chunk, Qt bridge, backend Cython binary and menu labels are present and byte-identical to official 54.20. |
| Does the original **local STM32** compilation work on the currently installed custom V1.11.04? | **No.** The build tree lacks `/usr/share/klipper/lib`; the build fails before compilation. |
| Does the official 1.0.6.54.20 tree still support the local STM32 build? | **Yes, offline.** With the official rootfs and its `lib`, the STM32F401/64 KiB/USART1 build succeeded. |
| Can the current custom workflow generate a correct STM32 firmware binary? | **No, as installed.** It produces no binary. Restoring the missing `lib` and supplying `cpp` makes the v0.13.0 build succeed, proving the regression is in the installed build tree rather than the source/compiler. |
| Was **flashing** tested? | **No.** No physical flashing, USB export, `line_write_printer`, or printer connection was performed. |

**Bottom line:** the feature is **visually present but not operationally supported for STM32 on the current custom V1.11.04 installation**. The exact failing mechanism is the legacy `rebuild_final.sh` exclusion of `/usr/share/klipper/lib`, compounded by a missing `cpp` program required by the newer custom Klipper v0.13 Makefile.

## 2. Visible controls versus capability

| Layer | Status | Evidence |
|---|---|---|
| Other Settings menu item | Present | `Other Settings` component routes to `/FirmwareTools`; label `phaseTwo.firmwareTools` |
| Firmware Tools page / motherboard menus | Present | `chunk-26ea2ad3.1462fec7.js`; embedded architecture/processor config and Generate button |
| Qt MyClass `compileConfig` | Present | `qt-browser` symbols; QML WebChannel `qtObject`; Klipper `.config` templates |
| Local backend methods | Present | `settings/models.cpython-37.so`; `/settings/printer/bin/` methods |
| Local build inputs | **Incomplete** | `/usr/share/klipper/lib` absent; `/usr/bin/cpp` absent; `readelf` absent (non-fatal) |
| Local build execution | **Fails** | Direct chroot test of current tree: `lib/kconfiglib/olddefconfig.py` and `lib/kconfiglib/genconfig.py` missing |
| Export-to-USB UI | Present, not executed | `FirmwareExport` → `copy_printer_binary_to_disk`; root path `/mnt/exUDISK`; no external USB mounted on current device |
| Board-flash UI | Present, not executed | `LineBrushFirmware` → `line_write_printer`; no physical flashing |

## 3. Root-cause evidence

### 3.1 `/usr/share/klipper/lib` is excluded from the custom image

The legacy builder script explicitly writes:

```text
# lib/ (205MB of MCU headers) excluded: marked skip-worktree in git, not needed at runtime
echo "usr/share/klipper/lib" > "$EXCLUDE_FILE"
mksquashfs ... -ef "$EXCLUDE_FILE"
```

Observed trees:

| Tree | Klipper source | `lib/` |
|---|---:|---:|
| Official 54.20 | 179 MiB, 1,821 files | **170 MiB present** |
| Current custom V1.11.04 | 37 MiB, 1,052 files | **absent** |

The justification “not needed at runtime” applies to the already-running Klipper/MCU images, but the original Printer Firmware Tools page explicitly runs `make` in that source tree. The missing directory contains both KConfig tooling (`lib/kconfiglib`) and MCU headers (`lib/stm32f4`, `lib/cmsis-core`, etc.), so it is required for **generation**, even when it is not needed for ordinary host runtime.

### 3.2 The missing data is recoverable from local Git metadata

The custom Klipper repository still tracks `lib` in HEAD (`4cc47cf56542944fdaed633acd525f3b7b17c2bc`) and marks 1,301 files under `lib` as skip-worktree. The Git pack in the custom rootfs contains the referenced objects (for example `HEAD:lib/cmsis-core/cmsis_version.h` and `HEAD:lib/stm32f4/system_stm32f4xx.c` resolve successfully).

On a disposable copy:

- restoring the 1,301 `lib` files from those Git objects made the build advance past Kconfig/headers;
- it then failed at `make: cpp: No such file or directory`;
- adding a `cpp` shim (the vendor tree has `arm-none-eabi-cpp` but no `cpp`) made the v0.13.0 build succeed.

The custom `.git` pack therefore provides an **offline recovery path for the legacy source tree**, but that path was not applied to the device in Phase 2.

### 3.3 The `cpp` prerequisite

- Official Klipper 0.11 Makefile: `CPP=$(CROSS_PREFIX)cpp`, so the cross-`cpp` binary is used.
- Custom Klipper 0.13 and pinned Klipper 0.14 Makefile: `CPP=cpp`.
- The current device has `/usr/share/gcc-arm-none-eabi/bin/arm-none-eabi-cpp` but no `cpp` in `/usr/bin` or the toolchain bin directory.
- Consequently, even after restoring `lib`, the current custom tree fails before linking.

The official 54.20 build does not need this `cpp` shim; the v0.14 prototype needs it.

### 3.4 Build error excerpts

Current custom tree, as installed:

```text
python3: can't open file 'lib/kconfiglib/olddefconfig.py': [Errno 2] No such file or directory
make: *** [Makefile:114: olddefconfig] Error 2

python3: can't open file 'lib/kconfiglib/genconfig.py': [Errno 2] No such file or directory
make: *** [Makefile:111: out/autoconf.h] Error 2
```

After restoring `lib` from Git objects, before adding `cpp`:

```text
make: cpp: No such file or directory
make: *** [Makefile:69: out/src/generic/armcm_link.ld] Error 127
```

After both repairs:

```text
Version: v0.13.0-656-g4cc47cf5
Linking out/klipper.elf
Creating bin file out/klipper.bin
```

The generated v0.13.0 binary was 34,156 bytes, SHA-256 `2e78d3354cb1448867848045c55e02c76cf99be9b0585ed2734c6c8fa01b4513`, with ELF entry `0x8010000`.

## 4. Official 54.20 comparison

The official tree contains `lib` and uses the older Makefile with cross-`cpp`. A direct offline build in a disposable copy of the official rootfs succeeded with the Ender-3 S1 Plus settings:

```text
Build: STM32F401, 64 KiB bootloader, USART1 PA10/PA9, 250000 baud
Result: out/klipper.bin, 23,284 bytes
SHA-256: 4fb8106a68ca020deb4f10edf057c1744509f0ff5564ad4adea7ed7af9e2bcca
ELF: ARM, entry 0x8010000
Version string: ?-20261220_081634-<workstation>
```

The official source’s version is **Klipper 0.11.0 base / Creality package 0.1.98**, vendor-modified; the exact vendor commit is not recorded in the rootfs. The `?` build version is due to missing Git/`.version` metadata.

## 5. Why prebuilt assets do not cure the regression

- `printer_config/firmware/` contains 32 prebuilt images (1.1 MiB) for known boards: STM32F103/F401/F407 variants, AVR1284P/2560, Huada HC32F460, and Q5/SR/Robin Nano assets.
- These prebuilt assets are separate from the Generate workflow. The firmware-generation page builds a requested configuration; it does not simply export `klipper_401_v02.bin`.
- No prebuilt-to-Ender-3-S1-Plus mapping was assumed. The official Ender-3 S1 Plus printer configuration explicitly calls for STM32F401, 64 KiB bootloader and USART1 PA10/PA9.
- The current custom rootfs still contains the prebuilt files, so the unrelated prebuilt/known-profile paths may remain; that is not a substitute for a functioning Generate button.

## 6. Required corrective work for the legacy target

1. Restore a complete, version-matched Klipper source tree for the legacy builder (including `lib`), or retain the v0.13.0 Git objects and add a documented offline checkout step after clearing skip-worktree. Do not modify the device during investigation.
2. Supply a build-environment `cpp` shim (or install an equivalent host `cpp`) for Klipper v0.13/v0.14.
3. Re-run the STM32F401 64 KiB/USART1 build and validate the ELF entry/vector table and generated binary.
4. Add a startup/health check that verifies the source tree, toolchain, `cpp`, and a dry build **before** presenting the Generate button as usable.
5. Keep the original UI/Qt/backend contract unchanged where possible; if the legacy backend stays in use, do not claim the Build button works until a test-through-the-endpoint succeeds.
6. Treat MCU flashing as an explicitly approved maintenance operation, not a blocker to the firmware-generation feature itself. No physical flash was attempted here.

## 7. Conclusion

The original feature was **broken by the custom image’s removal of the Klipper build tree**, not by the visible UI or by loss of the source objects. The current installed custom V1.11.04 displays the original controls but cannot complete a local STM32 compiler invocation. The source objects for `lib` remain recoverable offline from its Git metadata, and adding the missing `cpp` prerequisite makes a v0.13.0 build succeed; those corrections are not installed. The official 54.20 tree still builds locally. Actual flashing remains untested.
