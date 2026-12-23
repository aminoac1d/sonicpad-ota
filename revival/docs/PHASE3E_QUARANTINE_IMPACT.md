# Phase 3E - Impact of RC2 legacy MCU firmware quarantine

**Date:** 2026-12-23
**Scope:** read-only, offline verification of the RC2 change that moved all 32 prebuilt
MCU firmware assets from `/usr/share/klipper-brain/printer_config/firmware` to
`/usr/share/klipper-brain/legacy-mcu-quarantine/firmware`.
**Targets:** official 1.0.6.54.20 extraction + RC2 rootfs (`/root/phase3d-build/rootfs-rc2`,
identical vendor binaries to `artifacts/rootfs-subset`), original firmware copies in
`artifacts/phase3c/reference/klipper-brain`, and the RC2 vendor applications.
**No physical device, printer, USB stick, SD card or external network was used.**
Machine-readable evidence: [legacy-mcu-quarantine-impact.json](../artifacts/phase3e/legacy-mcu-quarantine-impact.json).
Reproducer: [phase3e_quarantine_impact.py](../tools/phase3e_quarantine_impact.py).

## 1. Executive answer

| Question | Answer |
|---|---|
| Did RC2 remove the right files? | Yes for its stated purpose. 32/32 audited assets are in `legacy-mcu-quarantine/firmware`, byte-identical (SHA-256 match); the stock `printer_config/firmware` directory is absent. |
| Does BootGuide printer-model selection still work? | **Yes, preserved.** The model list still returns all 50 profiles; no model was filtered out. |
| Does BootGuide config install still work? | **Yes, preserved.** All 50 `origin_file` config templates remain at their original paths and a live `/files/ copy_file` created `printer.cfg` normally. |
| Does BootGuide firmware copy to USB/SD still work? | **No - broken, and silently.** 40/50 models are in the `is_card` branch. All 40 have a missing `origin_bin`; 34 also have a missing `origin_serail_bin`. The backend returns `code=0000 success` while `cp` logs "No such file or directory" and nothing is written. The wizard advances. |
| Does BootGuide board line-write still work? | **No - broken.** 10/50 models are in the `is_line` branch; all 10 `line_hex` and all 7 `serial_line_hex` inputs are missing. The frontend passes them as `config_url` to `line_write_printer`, which drives `avrdude`/STM32 write helpers. |
| Does Firmware Tools Generate/Export still work? | **Yes, preserved.** That flow uses the v0.14.0 local MCU builder and its returned `config_url`; it does not read the quarantined directory. |
| Do factory reset / system upgrade / recovery scripts depend on the prebuilt files? | **No path dependency found.** Static only; factory reset and system upgrade were not executed. |
| Is the quarantine a hard block? | **No.** It removes the default distribution path. nginx no longer exposes it, but `/files/ copy_file` still accepts the quarantine path (verified live) and copies the legacy binary to `/mnt/exUDISK`. |
| RC3 recommendation | **Keep the quarantine, do not restore the prebuilt tree.** Make the missing sources fail loudly, disable/flag the legacy BootGuide firmware branches, and steer MCU firmware to generated-only v0.14 output. Regenerated per-board images can later be published under a validated generated path. |

The RC2 README claim that "the stock BootGuide model list cannot accidentally
distribute or line-flash an incompatible binary" is **true as an accident-prevention
statement** (the default paths are gone), but RC2 pays for it with two broken original
workflows and a **false-success** behaviour that may leave users believing firmware was
copied when it was not.

## 2. What was verified, and how

### 2.1 Quarantine state (RC2 rootfs)

| Check | Result |
|---|---|
| Audit asset count / bytes | 32 / 983,354 |
| Files under `legacy-mcu-quarantine/firmware` | 32 (983,354 bytes) |
| Quarantine files matching audit SHA-256 | **32/32** |
| Quarantine `manifest.json` asset count/bytes | 32 / 983,354 |
| `printer_config/firmware` present in RC2 | **No** (0 files) |
| Original copies in `artifacts/phase3c/reference/klipper-brain/printer_config/firmware` | 32 files; 32/32 match audit hashes |
| nginx alias exposing quarantine | none (`/klipper-brain_printer_config` aliases only `/usr/share/klipper-brain/printer_config`) |

The moved files are unchanged; this is a path change plus manifest, not a rewrite.
The sibling `legacy-mcu-quarantine` directory is outside the nginx alias root.

### 2.2 Vendor firmware data (not guessed from filenames)

`settings.printer_list.PRINTER_LIST` is the vendor's own 50-profile model catalog. It was
executed with the rootfs's **vendor CPython 3.7.8 under qemu-aarch64** (same binaries as
the device; `QEMU_LD_PREFIX=<rc2>`), not reconstructed from strings. It contains 5 groups:
Ender 27, CR 18, Flsun 2, Prusa 2, Sermoon 1.

Fields used by the original BootGuide:

| Field | Non-empty entries | After RC2 |
|---|---:|---|
| `origin_bin` (USB/SD firmware copy) | 50 | 48 real paths missing (2 are a pre-existing literal typo) |
| `origin_serail_bin` (serial SD-card variant) | 34 | 34 missing |
| `line_hex` (USB line-write) | 13 (only 10 `is_line` entries consume it) | 10/10 `is_line` inputs missing |
| `serial_line_hex` (serial line-write) | 7 | 7/7 missing |
| `origin_file` (config template) | 50 | **50/50 present** at the original path |
| `target_bin` | `/mnt/exUDISK` for all 50 | unchanged |
| `target_path` | `/mnt/UDISK/printer_config/printer.cfg` for all 50 | unchanged |

The union of firmware files referenced by `PRINTER_LIST` is **26 of the 32** quarantined
assets. Six quarantined assets are not referenced by any profile:
`klipper_401_64KBbootloader_CR10Smart_v02.bin`, `klipper_401_v02.bin` (top-level duplicate),
`serial/STM32F4_UPDATE/klipper_401_64KBBootloader_CR10Smart_serial.bin`,
`serial/klipper_103_64KBBootloader_CR10Smart_serial.bin`,
`serial/klipper_103_serial_usart2.bin`, `serial/klipper_401_64K_Bootloader_CR10Smart_serial.bin`.
Deleting or narrowing only those six would not preserve any broken workflow.

Vendor data defect found while classifying: `CR-10 S4` and `CR-10 S5` have the literal
`origin_bin` value `/usr/share/klipper-brain/printer_config/firmware /klipper_103_v02.bin`
(a space before the slash). That path did not exist before RC2 either. Both profiles are
`is_line: true, is_card: false`, so their `origin_bin` is not used by the BootGuide card
branch; the defect is pre-existing and is not counted as a RC2 regression.

### 2.3 Frontend control flow (fluidd-pad chunks in RC2)

| Chunk | What it does | Evidence |
|---|---|---|
| `chunk-6eb85d0b.211fbc8c.js` | BootGuide "device type" step: `get_printer_new_model_list`, model confirm `copy_file` with `origin_file` -> `target_path`; branches by `is_line` to `/lineFirstStep` or `/cardFirstStep` | tokens: `get_printer_new_model_list`, `copy_file`, `origin_file`, `target_path`, `is_line`, `is_card`, `cardFirstStep`, `lineFirstStep` |
| `chunk-1b823e68.f4f4a99d.js` | BootGuide `cardFirstStep` (1/4): checks `get_brain_info` UDisk status, then `copy_file` with `origin_file = connectType===0 ? origin_serail_bin : origin_bin`, `target_path = target_bin`; success -> `/cardSecondStep`, failure -> toast. Has `skipFirmwareImport` -> `/cardfourStep`. | tokens: `origin_bin`, `origin_serail_bin`, `target_bin`, `copy_file`, `get_brain_info`, `cardSecondStep`, `skipFirmwareImport` |
| `chunk-6f8e5008.e9d3487f.js` | BootGuide line-write step: polls `printer_usb_inserted_status`; Next calls `line_write_printer` with `config_url = connectType===0 ? serial_line_hex : line_hex`, `chip_model`; success -> `/lineSerialStep` or Klipper restart | tokens: `printer_usb_inserted_status`, `line_write_printer`, `serial_line_hex`, `line_hex`, `chip_model`, `firmwareFlash` |
| `chunk-437b3c7b.eb26fa57.js` | Firmware Tools **generated** firmware "pass to board": `line_write_printer` with `config_url = downloadUrl` returned by the builder | tokens: `line_write_printer`, `config_url`, `downloadUrl` |
| `chunk-6cc9054a.fd0fdb1c.js` | Firmware Tools **generated** firmware export: `copy_printer_binary_to_disk` with builder `downloadUrl` and `u_path` | tokens: `copy_printer_binary_to_disk`, `downloadUrl`, `u_path` |
| `chunk-26ea2ad3.1462fec7.js` | Firmware Tools Generate: `/api/feedback/get_mcu_config/`, `/api/feedback/update_klipper_bin/`, `/settings/printer/bin/ method=async_complie_klipper`, `config_url` | tokens: `get_mcu_config`, `update_klipper_bin`, `async_complie_klipper`, `config_url`, `config_text` |
| `chunk-3d56b242.62e724a8.js` | Factory reset confirm: `POST /settings/system_upgrade/` method `restore_factory` with `clear_*_data` flags | tokens: `restore_factory`, `/settings/system_upgrade/`, `clear_config_data` |

### 2.4 Vendor backend strings (whitelisted matches only)

`CrealityPrint/settings/models.cpython-37.so` (SHA-256 recorded in the JSON) contains:
`PrinterBinModule.copy_printer_binary_to_disk`, `PrinterBinModule.line_write_printer`,
`PrinterBinModule.thread_line_write_printer`, `PrinterBinModule.async_line_write_printer`,
`PrinterBinModule.check_write_line_printer_shell`, `PrinterBinModule.get_line_write_printer_result`,
`PrinterBinModule.async_complie_klipper`, `PrinterBinModule.get_complie_klipper_result`,
`NO_PRINTER_USB_SERIAL_PORT_INSERTED`, `write_line_printer_shell`,
`avrdude -carduino -p`, `avrdude -cwiring -p`, ` -b115200 -D -Uflash:w:`,
`line_write_printer|write_line_printer_shell:ret:`, `line_write_printer|prusa write_line_shell:`,
the remote compile URL `http://klipper-dev.cxswyjy.com:8070/api/feedback/update_klipper_bin/`,
and the builder output/log paths `/mnt/UDISK/.crealityprint/klipper_out` and
`/mnt/UDISK/.crealityprint/logs/klipper_mcu_make.log`.

`CrealityPrint/files/models.cpython-37.so` contains the `copy_file` handler and the special
Flsun commands:
`/bin/cp -r '%s/firmware.bin' '%s' && /bin/cp -r '%s/Robin_nano_v3.bin' '%s' && sync` and
`/bin/cp -r '%s/Robin_nano.bin' '%s' && /bin/cp -r '%s/Robin_nano35.bin' '%s' && sync`,
plus `FilesModule.copy_file`, `origin_file`, `target_path`, `SR-klipper`, `Q5-klipper` and
`copy file failed, rm target file:`.

`settings.printer_list.cpython-37.so` is the data module (25 `printer_config/firmware`
path strings in its first 900 printable strings).

### 2.5 Live API probe (real RC2 vendor Django in a disposable overlay chroot)

A throw-away overlayfs chroot of `rootfs-rc2` was created in `/root/phase3e-quarantine-probe`
(private upper layer; the RC2 rootfs itself was never modified). The vendor
`manage.py runserver 127.0.0.1:18014` (Django 2.2, vendor Python 3.7) was started and
queried on loopback; `/mnt/UDISK` and `/mnt/exUDISK` existed only inside the upper layer.
Requests and results are in `live_probe.probes` in the JSON.

Key observations:

1. **Model list still lists all models and stale firmware paths.**
   - `get_printer_new_model_list&category=Ender&subcategory=3` -> `code 0000`, 19 entries,
     19 with non-empty `origin_bin`; every key is returned, including `origin_bin`,
     `origin_serail_bin`, `line_hex`, `serial_line_hex`, `target_bin`, `target_path`.
   - `...category=Flsun&subcategory=all` -> 2 entries (Flsun Q5/SR) with directory
     `origin_bin` values.
   - No existence filtering was observed.

2. **copy_file for missing prebuilt firmware returns success while doing nothing.**
   - `POST /files/ {"method":"copy_file","params":{"origin_file":"/usr/share/klipper-brain/printer_config/firmware/STM32F4_UPDATE/klipper_401_v02.bin","target_path":"/mnt/exUDISK"}}`
     -> HTTP 200, `{"code":"0000","msg":"success","data":null}`; `/mnt/exUDISK` empty.
   - Same for `firmware/klipper_103_v02.bin` and the Flsun `firmware/Q5-klipper` directory.
   - Server log for each: `cp: can't stat '/usr/share/klipper-brain/printer_config/firmware/...': No such file or directory`.
   - The frontend treats `code 0000` as success and routes from `/cardFirstStep` to
     `/cardSecondStep`; the user has no error until they try to use the (empty) USB/SD.

3. **Config install still works.**
   - `copy_file` from `config/printer-Ender3s1-401.cfg` -> `/mnt/UDISK/printer_config/printer.cfg`
     -> `code 0000`; target created (5,791 bytes). The backend performs its normal stock
     adaptation (serial line rewritten, `[mcu rpi]` commented) rather than a byte copy; this
     is the expected config-install behaviour, not a quarantine effect.

4. **Quarantine paths remain copyable through the API.**
   - `copy_file` from `/usr/share/klipper-brain/legacy-mcu-quarantine/firmware/...` ->
     `code 0000` and files appear under `/mnt/exUDISK`:
     - `STM32F4_UPDATE/1798055969_klipper_401_v02.bin` (21,440 bytes; backend prefixes a timestamp),
     - `klipper_103_v02.bin` (21,720 bytes),
     - Flsun Q5: `Robin_nano.bin` (22,956) and `Robin_nano35.bin` (22,880).
   - Thus quarantine is a **default-path removal / reversibility control**, not an
     authorization boundary. If hard blocking is required, `/files/ copy_file` origins must be
     restricted or the legacy files moved out of API-reachable storage.

5. **Line-write probes (no serial hardware attached).**
   - `printer_usb_inserted_status` -> `inserted_status:false`.
   - `line_write_printer` with missing `klipper1284P_v02.elf.hex`, chip `atmega1284p`
     -> `code 4327`, "No printer USB serial port inserted!".
   - `line_write_printer` with missing `STM32F4_UPDATE/klipper_401_v02.bin`, chip `STM32F401`
     -> `code 4328`, "USB write printer failed!".
   - These are preflight failures because the chroot has no USB serial device; they do not
     prove what happens with a connected printer. Static evidence shows the same
     `config_url` is passed to `avrdude ... -Uflash:w:<file>` (AVR) or the STM32 USB writer;
     with the file absent the write cannot succeed. Physical flashing was **not** attempted.

## 3. Workflow-by-workflow verdicts

| # | Original workflow | Verdict | Why / evidence |
|---|---|---|---|
| 1 | BootGuide printer-model selection (`get_printer_new_model_list`) | **preserved** | 50 profiles in 5 groups returned; no existence filtering; live Ender/3=19, Flsun/all=2. Stale firmware fields still returned. |
| 2 | BootGuide config install on model confirm (`origin_file` -> `printer.cfg`) | **preserved** | 50/50 origin files exist; live copy created target and returned 0000; normal stock adaptation. |
| 3 | BootGuide SD-card/USB prebuilt firmware copy (`cardFirstStep`) | **broken (silent false success)** | 40/40 `is_card` models point at missing `origin_bin`; 34 also missing serial variant. Live copy returns 0000 with empty `/mnt/exUDISK`; cp logs ENOENT. Wizard advances; only `skipFirmwareImport` avoids it. |
| 4 | BootGuide board line-write of prebuilt firmware (`is_line`) | **broken (missing input files)** | 10/10 `is_line` models have missing `line_hex`; 7 serial variants also missing. Frontend passes those paths as `config_url`; backend builds avrdude/STM32 write commands. No serial hardware in lab, so backend returned 4327/4328 preflight; with hardware the absent file cannot be read. |
| 5 | Firmware Tools Generate / Export / LineBrush (v0.14.0 local builder) | **preserved** | Uses `/api/feedback/get_mcu_config/`, `/api/feedback/update_klipper_bin/`, `/settings/printer/bin/` (`async_complie_klipper`, `get_complie_klipper_result`); consumes returned `config_url`/`downloadUrl`; never reads `printer_config/firmware/`. |
| 6 | Direct nginx download `/klipper-brain_printer_config/firmware/<file>` | **blocked by design (404)** | Alias root is `.../printer_config`; `firmware/` absent; no alias for `legacy-mcu-quarantine`. Static inference; nginx was not started. |
| 7 | Direct `/files/ copy_file` API with stock firmware path | **broken, silently says success** | Live: code 0000 while nothing is copied (log ENOENT). Same false-success behaviour for Flsun directories and STM32 files. |
| 8 | `/files/ copy_file` with a quarantine path | **still works (quarantine not a boundary)** | Live: copies `klipper_103_v02.bin`, STM32F4 401 image and Q5 Robin images into `/mnt/exUDISK` when the caller supplies the quarantine path. |
| 9 | Factory reset (`restore_factory`), system/firmware upgrade, recovery scripts | **preserved - no dependency found** | No script hits for `printer_config/firmware`, `legacy-mcu-quarantine`, `klipper103_new.bin` or `STM32F4_UPDATE` in init/script dirs; factory reset calls `/settings/system_upgrade/ restore_factory` and config restore helpers; static only. |
| 10 | Existing prebuilt images as a board recovery path | **broken as a stock-UI path** | 26 referenced assets are quarantined; they remain on disk and API-copyable only if an operator deliberately supplies the quarantine path. No v0.14-validated recovery images exist yet. |

### Which models are affected

- **All 50** keep model selection and config install.
- **40** `is_card` models lose BootGuide USB/SD firmware copy: Ender 25
  (Ender/2 1, Ender/3 18, Ender/5 4, Ender/6 1, Ender/7 1), CR 12
  (CR/6 3, CR/10 5, CR/30 1, CR/200 2, CR/M4 1), Flsun 2 (Q5, SR), Sermoon 1 (D1).
  A concrete list of every profile with `origin_bin`/`origin_serail_bin` state is in
  `printer_list.entries[].flows` in the JSON. 34 of these also have a serial SD-card
  variant that is missing.
- **10** `is_line` models lose line-write: Ender 2 (`Ender-3 Pro`, `Ender-5 Plus`),
  CR 6 (`CR-10`, `CR-10 S4`, `CR-10 S5`, `CR-10 V2`, `CR-10 V3`, `CR-10S Pro V2`),
  Prusa 2 (`Prusa MK3S`, `Prusa mini`).
- The model list still shows the stale firmware fields; only the BootGuide branch chosen
  by `is_card` vs `is_line` determines which broken path a user hits.

## 4. Recommendation for RC3

**Keep the quarantine. Do not restore the stock prebuilt tree. Replace the silent/
incomplete behaviour with explicit blocked-or-generated behaviour and loud failures.**

Why not restore:

- Audit reason for all 32 assets: "prebuilt firmware older than pinned Klipper v0.14.0
  host; not regenerated or compatibility-validated". No asset is shown to be v0.14-safe;
  therefore there is no evidence-backed "narrow" subset to un-quarantine.
- Restoring the directory would re-enable accidental distribution of unvalidated images to
  known boards and undo RC2's safety improvement.

Why not leave RC2 exactly as is:

- 40/50 models take the card branch whose copy step silently reports success and leaves
  the USB empty; 10/50 models take a line-write branch whose input file is gone.
- Stale `origin_bin`/`line_hex` paths are still advertised by `get_printer_new_model_list`.
- Only the skip button or the separate Firmware Tools builder provides a way forward.

Concrete RC3 actions (in priority order):

1. **Fail loudly in `/files/ copy_file`:** verify `origin_file` exists; check the cp/subprocess
   result; return a non-0000 error when the source is missing. Never let `/cardFirstStep`
   advance on a missing firmware source.
2. **Fail loudly in `/settings/printer/bin/ line_write_printer`:** verify `config_url` exists
   before touching any USB/serial writer; return a clear error code/message.
3. **Make the legacy BootGuide UI truthful:** for profiles whose firmware lives only in
   quarantine, mark the prebuilt firmware branch unavailable or skip it by default and point
   users to Firmware Tools -> Generate -> Export (v0.14.0 builder). Keep config install and
   the skip path working (both already work).
4. **Stop advertising dead paths:** in `get_printer_new_model_list` either omit the legacy
   `origin_bin`/`origin_serail_bin`/`line_hex`/`serial_line_hex` values or mark them
   `legacy_blocked: true` until validated outputs exist.
5. **Generated-only path for MCU firmware:** keep the 32 legacy files quarantined with the
   manifest/README (reversible evidence). When board recovery images are needed, regenerate
   each board from the pinned v0.14.0 source, validate it, record the exact config/source
   manifest, and publish the generated outputs under a new validated path. Do not restore
   the old prebuilt files.
6. **If a hard block (not just accident prevention) is intended:** restrict `/files/ copy_file`
   origins to allowed directories and/or move the quarantine out of API-readable storage.
   Today an operator or script that knows the quarantine path can still copy the old binaries
   to `/mnt/exUDISK` (verified live).

Not recommended: restoring the whole firmware tree; deleting only the six unreferenced
assets; keeping silent quarantine without the UI/API changes above.

## 5. Limitations

- No physical printer, USB stick, SD card or serial device was present. Actual MCU flashing
  and physical recovery remain unverified. The line-write live probes stopped at the
  backend's no-hardware preflight (4327/4328); static command evidence shows the missing
  `config_url` is the flash input.
- Factory reset and system upgrade were not executed (destructive/reboot paths); their
  verdict is static string/script analysis only.
- Live model-list probes covered `Ender/3` (19 entries) and `Flsun/all` (2 entries). The full
  50-profile classification comes from the evaluated `PRINTER_LIST` data, which the endpoint
  returned unchanged for a category.
- nginx behaviour after quarantine was inferred from the alias mapping; no nginx process
  was started in the chroot.
- The quarantine is reversible by design; the vendor `PRINTER_LIST` still contains the old
  firmware paths and `/files/ copy_file` accepted the quarantine path in the probe.
- The vendor's literal `firmware /klipper_103_v02.bin` typo for CR-10 S4/S5 predates RC2 and
  is not a quarantine regression.

## 6. Reproduce

Inside WSL (root, so the disposable overlay/chroot probe can run):

```bash
cd "/mnt/h/Ai projects/SonicPad/sources/github/sonicpad-ota"
python3 revival/tools/phase3e_quarantine_impact.py \
  --rc2-rootfs /root/phase3d-build/rootfs-rc2 \
  --reference-klipper-brain "/mnt/h/Ai projects/SonicPad/artifacts/phase3c/reference/klipper-brain" \
  --out revival/artifacts/phase3e/legacy-mcu-quarantine-impact.json \
  --live-probe --probe-port 18015
```

The tool's outputs in this run: 32/32 quarantine hashes match, stock firmware directory
absent, 50 profiles (Ender 27 / CR 18 / Flsun 2 / Prusa 2 / Sermoon 1), config origin files
50/50 present, card-source missing 40/40 USB and 34/34 serial, line-write missing 10/10,
26/32 assets referenced, 32 reference originals hash-matched. The live probe creates and
removes `/root/phase3e-quarantine-probe`; it never writes to the RC2 rootfs or a device.
Without `--live-probe`, pass `--printer-list-json <dump>` to run the static analysis with a
normal Python 3 interpreter (e.g. on Windows via the UNC rootfs path).
