# MCU Builder Architecture

**Date:** 2026-12-20  
**Status:** design plus offline build prototype; not installed on the device; no physical flashing or device write.  
**Priority:** preserve the original SonicPad printer-firmware-generation feature while moving to the pinned Klipper v0.14.0 host/MCU source line.

## 1. Goals and constraints

1. Keep the **original UI**: Other Settings → Printer Firmware Tools → Motherboard Firmware Compile → Generate → Export; original menus, labels and supported choices.
2. Keep the original **Qt MyClass `compileConfig`** bridge for STM32, and the original non-STM32 config-generation contract where possible.
3. Replace the broken vendor source-tree/build assumptions with a **versioned, offline MCU build service**.
4. Keep the **legacy custom V1.11.04** and **official stock 54.20** targets untouched and recoverable.
5. Use the same pinned Klipper v0.14.0 source as the modern host; any host release must ship with its matching MCU build capability.
6. Never require a remote compilation service for normal operation. No physical flashing, printer commands, device writes or service changes in this phase.
7. Owner accepts MCU reflashing when required; it is a normal approved maintenance/integration step, not a project blocker.

## 2. Existing contract that must be preserved

The audit established these original surfaces:

- UI routes: `/FirmwareTools`, `/SelectExportWay`, `/FirmwareExport`, `/LineBrushFirmware`.
- Qt bridge: `MyClass.compileConfig` → Klipper `.config` data; the `MyClass`/`qtObject` WebChannel registration in `main.qml`.
- Local backend methods:
  - `POST /settings/printer/bin/` with `method: "async_complie_klipper"` and `params.config_text` / `params.dn`;
  - `GET /settings/printer/bin/?method=get_complie_klipper_result` returning `config_url`;
  - `POST /settings/printer/bin/` with `method: "copy_printer_binary_to_disk"` and `params.url` / `u_path`;
  - `POST /settings/printer/bin/` with `method: "line_write_printer"` and `params.config_url` / `chip_model` (flashing path; not tested).
- Current local backend command: `cd /usr/share/klipper&&make clean&&make -j6 > /mnt/UDISK/.crealityprint/logs/klipper_mcu_make.log`.
- Remote non-STM32 endpoint in the frontend: `http://klipper-dev.cxswyjy.com:8070/api/feedback/update_klipper_bin/` (not contacted).
- Export path: `/mnt/exUDISK` selected via `FileMode`; current device had no external USB mounted.

The updated builder should preserve the **route names, UI controls, JSON shapes and export/flash paths**, while replacing the behind-the-scenes build source and environment.

## 3. Recommended target architecture

```text
Original UI (unchanged)
  └─ FirmwareTools / Qt MyClass compileConfig (unchanged)
       └─ local compatibility endpoint (/settings/printer/bin/)
            └─ MCU build adapter (new)
                 ├─ versioned Klipper source: /mnt/UDISK/sonicpad-runtime/mcu-build/<source-pin>/
                 ├─ vendor ARM/AVR toolchain + cpp shim
                 ├─ per-build work dir (disposable, output-only)
                 └─ result: config_url + klipper.bin/klipper.elf + manifest
                      ├─ original copy_printer_binary_to_disk → /mnt/exUDISK
                      └─ original line_write_printer → approved flashing/tool path
```

### 3.1 UI, Qt and menus

- Do **not** rebuild or rewrite the frontend menu JSON or Qt `compileConfig`; keep the original `fluidd-pad`, `qt-browser`, QML bridge and request names.
- Keep the original architecture/processor model choices. A future Klipper source may contain more families than the original UI; do not silently expose new menu entries as part of this work.
- Keep `compileConfig`'s config contract for STM32. The offline test used the same effective STM32F401/64 KiB/USART1/250000 configuration.
- Keep the original Export and Board-flash routes; the builder only supplies `config_url`/binary outputs they already expect.

### 3.2 Backend adapter

Implement a small local **MCU build adapter** that intercepts only the relevant `/settings/printer/bin/` methods. It can be fronted by the existing local web server route or provided as a localhost service while the original UI continues to call the same URLs. The legacy Cython backend remains available as rollback and for export/flash paths until separately validated.

Adapter responsibilities:

- Accept the original `config_text`/`dn` JSON payload. Validate length/content and write it to the build workspace as a Klipper `.config`; do not use shell interpolation of untrusted text.
- Choose a **versioned source directory** from the pinned builder release matching the host Klipper release.
- Run the build in a disposable workspace with the vendor toolchain; publish the resulting `klipper.bin` and optional `.elf`/`.hex` to an owned output path.
- Return the original success/result shape (`code: "0000"`, `data.config_url`, or the established local equivalent) and preserve polling behavior.
- Preserve `copy_printer_binary_to_disk` and `line_write_printer` behavior. Flashing remains a separately approved physical operation and must not occur automatically after generation.
- Gate the Generate path on a **preflight** that verifies source `lib`, `cpp`, toolchain, writable workspace and config compatibility. Do not show “available” if the build engine cannot run.
- Replace the remote non-STM32 path with the local adapter. The remote URL must not be required or silently contacted. The UI can keep its URL structure if redirected to a local endpoint.

### 3.3 Versioned build environments

Each pinned host release owns an immutable build record:

```text
/mnt/UDISK/sonicpad-runtime/mcu-build/
  releases/
    klipper-v0.14.0-c9559fa/
      source/                 # Klipper source, including lib/
      manifest.json           # source hash/commit, toolchain pins, config schema
      version                 # optional klippy/.version value
  toolchains/
    gcc-arm-none-eabi-6.3.1-aarch64/
    avr-gcc-5.4.0-aarch64/
  outputs/
    <build-id>/klipper.bin
    <build-id>/klipper.elf
    <build-id>/manifest.json
```

- Source: pinned Klipper v0.14.0 tarball SHA-256 `ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03`; commit `c9559fa04ec6b11fb1a9a1610903546319fcf310`.
- Include the full `lib` tree or a verifiably source-matched subset covering every UI-supported family; **never apply the legacy “not needed at runtime” exclusion**.
- Share one pinned ARM/AVR toolchain across source versions where compiler compatibility is verified; record the toolchain version in every firmware manifest.
- Add a build-environment `cpp` shim (`arm-none-eabi-cpp`/host `cpp`) because Klipper v0.13/v0.14 Makefiles use `CPP=cpp`; the vendor rootfs has no `cpp`.
- `readelf` is absent in the vendor rootfs; `check-gcc.sh` prints warnings but does not block the observed builds. Add validation tools to the build environment or perform ELF validation outside the vendor rootfs.
- Write `klippy/.version` (or build from a Git checkout) so generated firmware does not report `?`. The prototype can optionally inject a source-pin string; the host must also report matching metadata.
- Build workspaces must be disposable and must not modify `/usr/share/klipper` or the stock vendor tree. The source tree can be copied or read from UDISK into a build workspace; resulting artifacts go to an owned output directory.
- Prefer an unprivileged build user/namespace and explicit timeouts/quotas. The original backend hardcodes a shell `make` command; the adapter must replace that with controlled process execution.

### 3.4 Storage and efficiency

Measured on the extracted vendor files:

| Asset | Extracted/raw | zstd-3 compressed |
|---|---:|---:|
| `gcc-arm-none-eabi` | 365 MiB | **75 MiB** |
| `avr-gcc` | 123 MiB | **29 MiB** |
| Klipper v0.14.0 source + lib | 219 MiB | **16 MiB** |
| Official Klipper 0.11 `lib` alone | 170 MiB | **9.4 MiB** |
| Prebuilt firmware profiles (32 files) | 983,354 bytes (~0.94 MiB) | — |
| Official/custom rootfs total (each) | ~1.4 GiB | — |

Recommended storage policy:

1. Keep compressed, hash-verified archives of each Klipper source and toolchain; extract into a disposable workspace on demand.
2. Reuse the rootfs ARM/AVR toolchains when their versions are pinned; if a toolchain is embedded in the delivery, store it compressed and versioned rather than duplicating it per Klipper release.
3. Use the full compressed Klipper source (16 MiB for v0.14.0) rather than hand-curated partial trees; this keeps all UI families buildable. For a deliberate size-constrained profile, retain `lib/kconfiglib`, `lib/cmsis-core`, the selected STM32/SAM/LPC/RP library and required source families together with a checked manifest.
4. Keep the 32 small prebuilt firmware profiles as verified known-board assets, each with an explicit board/config/source manifest; never treat them as a substitute for the Generate path.
5. Device budget: UDISK has ~5.94 GiB free. A compressed versioned source plus extracted build workspace fits comfortably; do not use the 1 GiB `/tmp` tmpfs for a full source/toolchain extraction. Keep build outputs in an owned UDISK directory.
6. Retention: keep the last known-good build environment plus current; keep prebuilt profiles and recovery metadata immutable; never overwrite an existing source/archive/profile; store manifests and hashes with every artifact.

## 4. Offline build prototype

The prototype was exercised on a disposable arm64 vendor rootfs using the vendor `arm-none-eabi-gcc` 6.3.1 and Klipper v0.14.0 source. `cpp` was supplied by a symlink to the vendor `arm-none-eabi-cpp`, and build output validation was performed externally with host `readelf` because the vendor rootfs lacks `readelf`.

- Prototype tool: `tools/c4_phase2_build_mcu.py` (not installed on the device; writes only to a caller-provided disposable build root/output).
- Test profile: STM32F401, 64 KiB bootloader, USART1 PA10/PA9, 250000 baud, 8 MHz prototype clock, low-level options off.
- Result: `klipper.bin` **36,444 bytes**, SHA-256 `23c75bec917533dd98f755fbb501b7ab2b90e69b476011ea01d3838befeb4e3a`; ARM ELF entry `0x8010000`; version string `v0.14.0+c9559fa-20261220_085341-<workstation>`.
- The prototype preserves the UI-facing `.config` contract; it does not change frontend/Qt assets. A production adapter still needs the local endpoint integration and the UI-through-adapter tests.

## 5. Remote compile and update policy

### Remote
- Do not contact or require the remote service in production. The original remote path is a privacy/availability dependency (`config_text` + serial `dn` sent off-device).
- Keep the original non-STM32 UI selections, but route their build requests to the local versioned builder. If a family lacks a locally validated toolchain, mark it explicitly unavailable rather than silently using a prebuilt or remote result.

### Mandatory release policy

Every future Klipper host release (including v0.14.0 and later) must include:

1. **Matching source pin**: exact host Klipper commit and source tarball SHA-256; the MCU builder must use the same commit, not an older tree.
2. **Complete build inputs**: `lib`, scripts, Kconfig tooling, required toolchains, `cpp` shim and any version metadata.
3. **Versioned offline environment**: immutable record under the runtime tree; reproducible extraction; no network at build time.
4. **Original UI compatibility**: unchanged UI/menu/Generate/Export contract; adapter test of the original request/response shapes.
5. **Build matrix gate**: at minimum STM32F103, STM32F401 (Ender-3 S1 Plus), STM32F407 and AVR1284P/2560; every populated original UI family before claiming full support. Verify ELF entry/vector/flash offset from the selected bootloader and output hashes.
6. **Version metadata**: never emit `?` for a released firmware; embed the source pin and host version; record toolchain and config hashes.
7. **No silent downgrade**: a host release without a matching MCU builder is a failed release, not a fallback to v0.13/v0.11 or a remote server.
8. **Storage/retention**: compressed verified source/toolchain, last-known-good build environment, prebuilt profiles with manifests, and hardlinks/rollback; no overwrite of originals.
9. **Flashing separation**: Generate/Export may be tested offline; physical flashing remains an approved maintenance operation and must not be automatic after Generate.
10. **Regression tests**: keep the Phase 2 failure tests (missing lib, missing cpp, wrong MCU family, stale source pin) in CI so the original feature cannot silently regress again.

## 6. Rollout sequence

1. Add the build adapter and versioned v0.14.0 source environment in a disposable offline test first.
2. Run the full UI-contract/API test and the STM32F401 firmware build; validate the binary and manifest.
3. Run the build matrix for all populated UI families and add per-family availability gates.
4. Integrate the adapter behind `/settings/printer/bin/` without changing the UI/Qt assets; remove the remote dependency.
5. Obtain separate approval for any device installation/flash; preserve the legacy and stock targets.
6. Update the release policy so the MCU builder is a mandatory artifact of every Klipper host release.

**Current status:** the updated v0.14.0 builder is proven offline for STM32F401 only; it is not installed and no physical flashing has occurred.
