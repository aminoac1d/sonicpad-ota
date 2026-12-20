# Original SonicPad MCU Builder Audit

**Date:** 2026-12-20  
**Scope:** read-only audit of the currently installed custom **V1.11.04** installation and the official **1.0.6.54.20** rootfs; no physical flashing, printer commands, device writes or service changes.  
**Primary question:** does the original `Other Settings → Printer Firmware Tools → Motherboard Firmware Compile → Generate → Export` workflow still work, and by what mechanism was it originally implemented?

## 1. Executive summary

The original workflow is a **combination**, not a single mechanism:

1. **Local embedded Klipper cross-compilation** for STM32: the Qt `MyClass.compileConfig` bridge serializes the STM32 form into a Klipper `.config` payload; the frontend posts it to the local Django/Cython endpoint, which runs `make` in the embedded `/usr/share/klipper` source tree using the embedded aarch64-hosted ARM cross-compiler.
2. **A remote compile service** for the non-STM32 branch: the frontend uses a client-side JavaScript Klipper-config generator and posts `config_text` plus device serial `dn` to `http://klipper-dev.cxswyjy.com:8070/api/feedback/update_klipper_bin/`; only network-level failures fall back to the local endpoint.
3. **Prebuilt firmware assets** for known boards are shipped under `/usr/share/klipper-brain/printer_config/firmware/` (32 files, 983,354 bytes (~0.94 MiB)), alongside printer profiles. They are a separate asset/compatibility mechanism and are not the output of the Generate button.
4. **One embedded Klipper source tree** at `/usr/share/klipper` is used by the local builder and by the host services; there is no separately packaged MCU-only source tree.

**Regression finding:** the current custom V1.11.04 rootfs has the same UI/Qt/backend binaries as official 54.20 **but omits `/usr/share/klipper/lib`**, and also lacks a `cpp` program needed by the Klipper v0.13 build. Its STM32 local compile therefore fails. This is documented in [LEGACY_FEATURE_REGRESSION_REPORT.md](LEGACY_FEATURE_REGRESSION_REPORT.md).

## 2. Evidence examined

- Official Creality SonicPad **1.0.6.54.20** rootfs extracted fresh from the official SWU (`/usr/share/klipper`, `/usr/share/klipper-brain`, `/usr/share/fluidd-pad`, `/usr/share/gcc-arm-none-eabi`, `/usr/share/avr-gcc`, `/usr/bin`).
- Current custom **V1.11.04** rootfs decrypted from the verified Phase 1 partition backup, plus the current device inspected read-only.
- Original UI/backend files compared by SHA-256 between official 54.20 and custom V1.11.04.
- Original `Settings → Printer Firmware Tools` component, Qt `qt-browser`/MyClass binary strings, Django/Cython `settings/models` binary strings, Klipper source trees, and the open-source Klipper v0.11.0/v0.12.0/v0.14.0 references.

Key original UI/backend files are **byte-identical** in official 54.20 and current custom V1.11.04:

| File | SHA-256 |
|---|---|
| `/usr/bin/qt-browser` | `97503ea5f39306a4f2b81a4a8d7c7b7510648d4bd5f4cf9cc6ca395000f45678` |
| `/usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js` (FirmwareTools) | `81a1a7157becb3ea98f90ca4b2eff82b736a97f0f632010650fd87b0896a7831` |
| `/usr/share/klipper-brain/CrealityPrint/settings/models.cpython-37.so` | `4938d8c1483271709451f0b91e83e679896f120b6030d5fc88adc73f439353cd` |
| `/usr/share/klipper-brain/printer_config/mcu_params.json` | `59854f2e1cfb76aef965c4d644fad17630e98b04d85b4153e54e7e0d91aeb50a` |
| `/usr/share/klipper-brain/printer_config/firmware/klipper_401_v02.bin` | `ce746dd251402fec7f999d822c1c9a84994ec555b6344de8cf34d30f59cc231d` |

The relevant UI controls therefore still exist in the custom installation. The difference is in the build tree/toolchain population, not the visible frontend.

## 3. Frontend workflow

### Entry and component

- Other Settings has a menu item bound to `phaseTwo.firmwareTools` (“Printer Firmware Tools”) and routes to `/FirmwareTools` (`chunk-00320e6c.c48b2c01.js` and route table in `app.45351586.js`).
- `/FirmwareTools` resolves to `chunk-26ea2ad3.1462fec7.js`.
- User-visible strings include:
  - `firmwareTools`: “Printer Firmware Tools”
  - `firmwareCompilation`: “Motherboard Firmware Compile”
  - `generateFirmware`: “Generate printer firmware”
  - `generate`: “Generate”
  - `generateFirmFile`: “Firmware file being generated”
  - `generatedFirmTip`: “The firmware file has been generated, export it?”
  - `exportFirmware`: “Export firmware”
  - `mcuFrame`, `processorModel`, `processorMainFre`, `commInterface`, `baudRate`, `gpioPin`, `lowConfigObj`

### Form and flow

The component embeds a local `firmwareConfig` JSON (top-level keys `AVR`, `ATSAM`, `ATSAMD`, `LPC176X`, `STM32`, `GD32`, `RP2040`, `PRU`, `LINUX`, `SIMU`). It also reads an optional server copy through `/api/feedback/get_mcu_config/`; the normal path observed is the local embedded copy. The form starts at `AVR`; the user must choose the architecture, processor, bootloader, clock, communication interface and baud, plus optional low-level/GPIO settings.

Before generation, the frontend checks `udiskStatus` and device serial `dn`. On the current device `/mnt/exUDISK` was an empty directory with no external USB mounted; the static UI still shows the workflow, but this runtime gate can block generation unless USB is inserted.

### Local vs remote branch

At Generate, the component splits on `firmwareObj[1].value` (the **Micro-controller Architecture** selection):

- **STM32:** synthesizes a `qtRequest`, calls Qt MyClass via the WebChannel (`method: "compileConfig"`), and on `code == 100` sends `a.data` to `requestLocalBuild`. It does **not** call the remote service.
- **All non-STM32 architectures:** calls the client-side `compile_all(firmwareObj)` generator and `requestServerBuild(config_text, dn)`. A network/request exception is caught and falls back to `requestLocalBuild`; a valid HTTP response with a non-success code is reported as failure (there is no STM32 remote fallback in the other direction).
- `requestLocalBuild` POSTs to `/settings/printer/bin/` with `method: "async_complie_klipper"` and `config_text`; it then polls `method: "get_complie_klipper_result"` every 6 seconds (up to 30 times) until a `config_url` is returned.
- `requestServerBuild` POSTs to `$baseServeUrl + /api/feedback/update_klipper_bin/` with `{config_text, dn}` and uses the returned `config_url` directly.

## 4. Qt MyClass bridge

`/usr/share/web/pad/main.qml` imports `MyClassType`, declares a `MyClass` QML object with `WebChannel.id: "qtObject"`, registers it in the `WebChannel`, and forwards incoming `qmlMsgEvent` messages to the frontend through `myobj.webMsgEvent`. The frontend's QWebChannel wrapper also binds `qtObject`.

The `qt-browser` binary contains:

- `MyClass::compileConfig` and `MyClass::launchKlipper` symbols;
- Klipper `.config` templates, including `CONFIG_MACH_%1=y`, `CONFIG_BOARD_DIRECTORY="%1"`, `CONFIG_MCU="%1"`, `CONFIG_CLOCK_FREQ=%1`, `CONFIG_FLASH_START`, `CONFIG_RAM_START`, `CONFIG_RAM_SIZE`, `CONFIG_STACK_SIZE`, `CONFIG_SERIAL_BAUD`, `CONFIG_CANBUS_FREQUENCY`, `CONFIG_USB_*`, `CONFIG_INITIAL_PINS`, and the AVR/STM32 families;
- `/mnt/UDISK/QtConfig.config` and `.config` paths.

The bridge is therefore the local **STM32 configuration serializer/helper**. It does not replace the frontend or the local build endpoint; its output is consumed by the original local backend. The UI and MyClass binary are unchanged in custom V1.11.04.

## 5. Django/Cython local backend

The Cython module `/usr/share/klipper-brain/CrealityPrint/settings/models.cpython-37.so` contains:

- `PrinterBinModule.async_complie_klipper`, `complie_klipper`, `thread_complie_klipper`, `get_complie_klipper_result`;
- the local command string `cd /usr/share/klipper&&make clean&&make -j6 > /mnt/UDISK/.crealityprint/logs/klipper_mcu_make.log`;
- output/log paths including `/usr/share/klipper/.config`, `/mnt/UDISK/QtConfig.config`, `/mnt/UDISK/.crealityprint/klipper_out`, `/usr/share/klipper/out/klipper.elf.hex`, `/usr/share/klipper/out/klipper.bin`;
- `Creating hex file out/klipper.elf.hex` and `Creating hex file out/klipper.bin`;
- export/flashing handlers including `copy_printer_binary_to_disk`, `line_write_printer`, and `write_line_printer_shell`;
- the remote URL `http://klipper-dev.cxswyjy.com:8070/api/feedback/update_klipper_bin/` and references to `KLIPPER_COMPILE_URL` in global settings.

Thus the original local build is a real subprocess build in `/usr/share/klipper`, not merely an export of a prebuilt file. The backend’s output is then exposed as `config_url` for the original export/flash UI.

## 6. Export and flashing surfaces

- The Generate success dialog routes to `/SelectExportWay`, with two visible choices: **Pass to board** (`/LineBrushFirmware`) or **Export to USB flash drive** (`/FirmwareExport`).
- `FirmwareExport` uses the `FileMode` component rooted at `/mnt/exUDISK` and POSTs `method: "copy_printer_binary_to_disk"` with `{url: downloadUrl, u_path}` to `/settings/printer/bin/`. Success reports the path under `/mnt/exUDISK`.
- `LineBrushFirmware` checks `printer_usb_inserted_status`, then POSTs `method: "line_write_printer"` with `{config_url, chip_model}` to `/settings/printer/bin/`. The frontend includes `atmega1284p`-specific tip routing.
- These are **UI/backend surfaces only**. No external USB was mounted on the audited device, and no physical flashing or printer command was attempted.

## 7. Mechanisms: definitive classification

| Mechanism | Presence | Evidence |
|---|---|---|
| Local cross-compilation | **Yes, for STM32** | Qt `compileConfig` → frontend `/settings/printer/bin/` local endpoint; backend `make` command; vendor `arm-none-eabi-gcc` + Klipper source/lib |
| Precompiled firmware combinations | **Yes, separate** | 32 files / 983,354 bytes (~0.94 MiB) under `printer_config/firmware/`; known-board profiles and images |
| Remote compilation service | **Yes, for non-STM32** | frontend hardcoded `http://klipper-dev.cxswyjy.com:8070/api/feedback/update_klipper_bin/`; backend global settings have dev/prod `KLIPPER_COMPILE_URL` entries; no network call was made |
| Separate embedded MCU-only Klipper source tree | **No** | One `/usr/share/klipper` tree, including `src`, `lib`, `scripts`, `Makefile`; no separate MCU source tree found |
| Combination | **Yes** | All of the above; local STM32 and remote non-STM32 paths share the same UI |

The remote service is not required for the original STM32 branch, but it is an enabled path for the other architectures. Fully offline operation is not the current behavior.

## 8. Toolchains and source content

| Component | Official 54.20 | Current custom V1.11.04 |
|---|---|---|
| `/usr/share/klipper` | 179 MiB, 1,821 files | 37 MiB, 1,052 files |
| `/usr/share/klipper/lib` | **170 MiB present** | **absent** |
| Klipper Git metadata | none (no `.git`) | `.git` present, HEAD `4cc47cf56542944fdaed633acd525f3b7b17c2bc` |
| Klipper source label | `docs/Releases.md` begins **Klipper 0.11.0**; Creality package recipe `PKG_VERSION:=0.1.98` | `git describe` = **`v0.13.0-656-g4cc47cf5`** |
| `/usr/share/gcc-arm-none-eabi` | 365 MiB, aarch64-hosted `arm-none-eabi-gcc` **6.3.1** | same tree present |
| `/usr/share/avr-gcc` | 123 MiB, aarch64-hosted `avr-gcc` **5.4.0** | same tree present |
| `make` / Python | GNU Make 4.3; Python 3.7.8 | same |
| `cpp` | absent as `/usr/bin/cpp`; `arm-none-eabi-cpp` present | absent |
| `readelf` | absent (build script prints warning) | absent |

The official 54.20 source is not identical to upstream Klipper v0.11.0: compared with the upstream v0.11.0 tarball, 1,790 files are common, **120 non-lib files differ**, 31 vendor files are extra, and no files are missing. The rootfs has no `.git`/version metadata, so the exact Creality fork commit cannot be recovered from the installed tree; its precise upstream base is **0.11.0** and its package recipe labels it **0.1.98**. The current custom tree has a precise, verifiable Git version: **`v0.13.0-656-g4cc47cf5`**.

## 9. The `rebuild_final.sh` lib exclusion

The preserved builder script contains the explicit statement:

> `# lib/ (205MB of MCU headers) excluded: marked skip-worktree in git, not needed at runtime`

It writes `usr/share/klipper/lib` to an `mksquashfs -ef` exclude list. The extracted official 54.20 tree has a **170 MiB** `lib` directory; the custom V1.11.04 tree has none. The reasoning “not needed at runtime” is true for the already-built Klipper host and MCU images, but **false for the original firmware-generation feature**, which invokes `make` in that source tree.

The 1,301 `lib` files remain present as Git objects in the custom rootfs (`skip-worktree`), so they are recoverable offline from that Git metadata; the current working tree still does not contain them. This is a recoverable root cause, not lost source, but the installed feature is broken until the files are restored.

An additional compatibility issue was found: Klipper v0.13/v0.14 uses `CPP=cpp` in the Makefile, while the custom rootfs has only `arm-none-eabi-cpp` and no `cpp`. After restoring `lib` from Git objects, the custom build still failed at `make: cpp: No such file or directory`; adding a `cpp` shim made the build succeed.

## 10. Conclusion

**The original UI, Qt bridge, local/remote workflow and backend methods are still present and were audited.** The original implementation is a combination of local STM32 cross-compilation, remote non-STM32 compilation, prebuilt known-board assets, and one embedded Klipper source tree.

**The currently installed custom V1.11.04 no longer successfully supports local STM32 generation** because the build tree was stripped and the Klipper v0.13 build’s `cpp` prerequisite is absent. Its visible controls are not evidence of successful compilation or valid firmware generation. The official 54.20 tree supports the local build when its `lib` is present and its older cross-`cpp` Makefile is used. See the regression and offline test reports for the direct test evidence and the updated v0.14.0 prototype.
