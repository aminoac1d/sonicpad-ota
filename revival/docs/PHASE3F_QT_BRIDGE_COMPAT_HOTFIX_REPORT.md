# Phase 3F — physical vendor Qt bridge compatibility hotfix report

**Date:** 2026-12-24  
**Branch:** `phase2d/native-builder-corrections`  
**Device:** RC4 slot B (`root=/dev/mmcblk0p8`, `boot_partition=bootB`,
`root_partition=rootfsB`), running the validated post-boot RC4 hotfix  
**Status:** **GO for original UI Generate → Export on the physical Sonic Pad;
STOPPED before printer MCU flashing**  

## 1. Result

The physical vendor `qt-browser` bridge was producing a legacy/incomplete
Klipper config. The compatibility hotfix was implemented, deployed as a
reversible overlay patch, and validated on the actual Sonic Pad through the
original **Other Settings → Printer Firmware Tools → Generate → Export**
workflow.

The exported USB file is:

| Field | Value |
|---|---|
| Path | `/mnt/exUDISK/klipper.bin` |
| Size | **36,444 bytes** |
| SHA-256 | `10c982220138a1830107602ff89741afe211ea72648bf2df305fa7e284ecda47` |
| Build ID | `3749a3f208d644a7a1617be94b83cea3` |
| Build time | 2026-12-24T21:00:07Z |
| Manifest match | **byte-for-byte match to manifest outputs.klipper.bin** |

Two successful Generate requests were observed before Export; the generated
dialog/export URL used the second build. Both builds are valid and have the
same modern config hash; the USB file matches the exported second build, not
the earlier first build.

No printer MCU flash was performed. No SonicPad SWU was flashed. Slot A and
all pre-existing USB files remain unchanged.

## 2. Root cause confirmed

Two real physical `compileConfig` requests were captured in
`revival/artifacts/phase3f/qt-bridge/physical-requests.json`:

- attempt 1 build `82e00d38c2be452d9c12bcf89e6866cb` — default
  `Bootloader:"4000"` / `Interface:"USB_PA11_PA12"`;
- attempt 2 build `4d61b71f72684dea81cfaf9295b20c36` — corrected
  `Bootloader:"10000"` / `Interface:"SERIAL_USART1"`.

Both had `MCU:"STM32F401"`, `Clock:"8000000"`, `extraOptions:false`.
Even the corrected request produced a vendor config with:

- `CONFIG_LOW_LEVEL_OPTIONS=y` despite `extraOptions:false`;
- legacy `CONFIG_FLASH_START=0x8000000` / `CONFIG_USBSERIAL=y`;
- `CONFIG_CLOCK_REF_FREQ=` empty;
- no active `CONFIG_STM32_FLASH_START_10000`, no active
  `CONFIG_STM32_SERIAL_USART1`, no active clock-reference choice.

Both builder runs ended after `make olddefconfig` in the builder's profile
validation, before compilation. No outputs were published and `/mnt/exUDISK`
had no `klipper.bin`.

The original UI's `searchResult()` only closed the spinner on
`code=="0000"` with `data.config_url`; a `status:"failed"` reply was treated
as pending, and after 30 polls the failure toast did not reset
`isRequestLoading` or close `GenerateFirmDialog`.

## 3. Implementation

### 3.1 Generic adapter — no F401 workaround

`revival/tools/phase3f_qt_bridge_compat.py`:

- consumes the exact physical `compileConfig` request fields and cross-checks
  the legacy Qt config's `CONFIG_MCU`, model symbol and core clock;
- maps **all 13 STM32 processor selectors**, all 14 bootloader offsets, all
  five clock references and all 17 serial/USB/CAN interfaces through
  `mcu_builder/profiles.py` (derived from pinned Klipper v0.14 Kconfig);
- emits explicit v0.14 symbols:
  `CONFIG_STM32_FLASH_START_<offset>=y`,
  `CONFIG_STM32_CLOCK_REF_<ref>=y`, `CONFIG_CLOCK_REF_FREQ=...`,
  the selected interface symbol and `CONFIG_SERIAL_BAUD` or
  `CONFIG_CANBUS_FREQUENCY`;
- uses Kconfig defaults for omitted serial baud (250000) / CAN speed
  (1000000) only, never invents a missing MCU/bootloader/clock/interface;
- fails closed on missing, unknown, conflicting or ambiguous values; a
  conflicting alias pair such as `Bootloader:"4000"` +
  `bootloaderOffset:"10000"` is rejected;
- emits low-level symbols only when `extraOptions:true`, with validated USB
  IDs, serial/CHIPID choice, GPIO pins and F103-only `DISABLE_SWD`;
- contains no `"STM32F401"` literal.

`revival/tools/phase3f_mcu_builder_qt_service.py` runs the **unmodified**
release builder (`mcu_builder.service`) and wraps `_json_body`; only
`async_complie_klipper` requests with a STM32 `qt_request` are translated.
All other methods/requests pass through. Every adapter decision is recorded
in `/mnt/UDISK/sonicpad/state/qt_bridge_compat.jsonl`.

The installed wrapper path is `/usr/lib/sonicpad/mcu_builder.service_compat.py`;
the init command keeps the exact argv token `mcu_builder.service`, which the
wrapper strips before argparse. This is required for the health supervisor's
builder freshness matcher. The release tree and archive were not edited.

### 3.2 Frontend failure handling

`revival/tools/phase3f_qt_bridge_hotfix.py` patches the overlay copy of
`/usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js` (original SHA-256
`81a1a7157becb3ea98f90ca4b2eff82b736a97f0f632010650fd87b0896a7831`):

- `requestLocalBuild` now relays `qt_request:this.qtRequest` with the
  existing `config_text`; the vendor Qt bridge call and the original
  generated/export dialog flow remain;
- `searchResult()` handles `data.status=="failed"` immediately, clears
  `isRequestLoading` and closes `GenerateFirmDialog`, shows the original
  failure toast and logs the error;
- the 30-poll limit and request exceptions also clear the spinner/dialog;
- `requestLocalBuild` checks the immediate POST response and fails promptly
  on a non-`0000` response or network error instead of waiting for a build
  that never started.

The patched chunk is **101,872 bytes**, SHA-256
`5ccfcdd5af3ce6555236df102ebd519879441319d5a98d018b198880b2208016`;
`node --check` on the full patched file passed. nginx access log after the
browser restart confirms `GET /js/chunk-26ea2ad3.1462fec7.js` returned
101,872 bytes to the Qt browser.

### 3.3 Reversible deployment

Applied with `phase3f_qt_bridge_hotfix.py apply` at
2026-12-24T20:34:28Z. Backup root:

`/mnt/UDISK/sonicpad/hotfix/qt-bridge-20261224T203428Z`

It contains originals and `manifest.json`; changed overlay targets:

| Path | Original | Final |
|---|---|---|
| `usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js` | `81a1a715…7831` | `5ccfcdd5…8016` |
| `etc/init.d/sonicpad-builder` | `ff6af211…8bf3` | `480068e6…4823` |
| `usr/lib/sonicpad/phase3f_qt_bridge_compat.py` | absent | `1538e6a1…c69d` |
| `usr/lib/sonicpad/mcu_builder.service_compat.py` | absent | `10acd466…704f` |

`rollback` was exercised successfully during deployment (the first wrapper
invocation lacked the health-matcher token; the hotfix was rolled back and
reapplied with the token). The current backup is the final one above.
Running `phase3f_qt_bridge_hotfix.py rollback --root / --backup-root
/mnt/UDISK/sonicpad/hotfix/qt-bridge-20261224T203428Z`, then restarting
`sonicpad-builder` and `browser`, restores the original overlay files and
removes the two overlay modules. The release tree, slot A, user data and USB
contents are untouched.

## 4. Verification

### 4.1 Tests and Kconfig

- `PYTHONPATH=revival python3 -m unittest discover -s revival/tools -p 'test_*.py'`
  → **113 tests passed** in 57.2 s, including **22 new Qt bridge tests**.
- New tests cover both real physical requests, all 13 STM32 models, all
  bootloader/clock/interface mappings, raw physical UI values, ambiguity and
  conflict rejection, low-level gating, legacy-config cross-checks, frontend
  patch idempotence/failure branches, and disposable-root apply/rollback.
- Actual pinned Kconfig validation (`make olddefconfig` against extracted
  `klipper-v0.14.0.tar.gz`) passed for **15/15** configs: both real physical
  requests plus all 13 STM32 model selectors. Report:
  `revival/artifacts/phase3f/qt-bridge/kconfig-validation.json`.
- `revival/tests/phase2b/test_routing_proxy.py` passed; the separate Phase 2B
  builder test module requires lab paths `/configs` and
  `/opt/sonicpad-mcu-builder`, which are not present in this host, so those
  tests were not runnable. Live builds in section 4.2 validate the builder.

### 4.2 Live Generate

Adapter records (both `status=applied`, same modern config SHA-256
`341e82cace12e71077dc2131c0aa2e7174cb2bdb8fd7792d80571e38204b5016`):

- 20:52:45Z → build `d691ad66b0d1475983fd828d41c225e1`, created
  20:53:48Z, `klipper.bin` 36,444 B SHA-256
  `64137995084767612be7fad595905e484f1d28b0a8ce27b0ed3afa20e4db6db6`;
- 20:59:05Z → build `3749a3f208d644a7a1617be94b83cea3`, created
  21:00:07Z, `klipper.bin` 36,444 B SHA-256
  `10c982220138a1830107602ff89741afe211ea72648bf2df305fa7e284ecda47`.

Exported build manifest (`3749a3f208d644a7a1617be94b83cea3`):

- schema `sonicpad-mcu-build/2`, `status:"success"`;
- source `v0.14.0`, commit `c9559fa04ec6b11fb1a9a1610903546319fcf310`,
  archive SHA-256 `ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03`;
- `version.requested = "v0.14.0+c9559fa"`;
  `version.embedded = "v0.14.0+c9559fa-20261224_215947-spad-d399"`;
  `version.verified = true`;
- selected: **64KiB bootloader**, offset **65536**,
  `CONFIG_STM32_FLASH_START_10000`; **8 MHz crystal**,
  `CONFIG_STM32_CLOCK_REF_8M`; **Serial USART1 PA10/PA9**, baud **250000**,
  `CONFIG_STM32_SERIAL_USART1`;
- effective config: `mcu:"stm32f401xc"`, core clock **84 MHz**, flash
  262144, RAM 65536 at `0x20000000`, `low_level_options:false`;
- board profile matched: `ender3_s1_plus_cr_fdm_v24s1_301_stm32f401_64k`,
  **Creality Ender-3 S1 Plus (CR-FDM-V24S1-301)**; `crystal_verified:true`,
  `known_board_mismatches:[]`, `physical_flash_eligible:true`,
  `actual_hardware_validated:false`;
- validation: `application_addr` / `entry` / `text_addr` **0x8010000**,
  vector SP **0x20010000**, reset **0x801266d**, flash limit **196608**;
- outputs: `klipper.bin` 36,444 B SHA-256 `10c98222…da47`;
  `klipper.elf` 474,120 B SHA-256 `e3383261fa51d7a29664f1876c1bc9eed0aa25643f90ffcfe72d9cf99bcc6bd8`.

### 4.3 Live Export

- Original UI Export succeeded: dialog reported `/klipper.bin Export
  successful!`.
- `/mnt/exUDISK/klipper.bin` exists, **36,444 bytes**, mtime
  21:00:29Z, SHA-256 `10c982220138a1830107602ff89741afe211ea72648bf2df305fa7e284ecda47`;
  `cmp` against the exported build output is **byte-identical**;
  hash and size equal `manifest.outputs["klipper.bin"]`.
- The earlier build `d691…` shares the first 36,340 bytes with the exported
  `3749…` build and differs only in the final 104-byte embedded
  timestamp/hash area; the exporter's path/URL and manifest both identify
  `3749…` as the exported build.

### 4.4 Final safety state

- Release: `rootfs=1.0.6.54.24-rc4`, `runtime=rc4`, `base=1.0.6.54.20`;
  root `/dev/mmcblk0p8`; `boot_partition=bootB`, `root_partition=rootfsB`.
- Health: `healthy:true`, `current:"rc4"`, `trial:null`,
  `failure_streak:0`, `verify_ok:true`; all freshness entries 1 including
  `builder:1`, `proxy:1`, `klipper_slot_1:1`, Moonraker slots 1–4.
- Wrapper process PID 4409:
  `/mnt/UDISK/sonicpad/current/python/bin/python3.12
  /usr/lib/sonicpad/mcu_builder.service_compat.py mcu_builder.service --port 8070`;
  builder `/health` is `status:ok`, source `v0.14.0`, commit `c9559fa…`.
- Slot A raw partitions unchanged:
  `mmcblk0p5` = `84eeb658e208ac823ae41c4bdca4468023f6b9a060156e59808bdb0500bd354d`;
  `mmcblk0p7` = `71341330b45102908ab219228a6e60eced9b21dcba163336f642ecc98af3d9b6`.
- `/mnt/exUDISK/config.ini` (195 B) and the prior
  `t800-sonic_lcd-ab_1.0.6.54.24.swu` (502,370,816 B) are unchanged
  (mtime Dec 24 03:45); no new SWU was flashed; no `/tmp/upgrade.json` or
  `/tmp/swupdate_param_file` pending files.
- **No printer MCU write or flash occurred.** `actual_hardware_validated`
  remains false. A later flash requires explicit owner approval and a
  separately selected, reviewed flash method (the original Pass-to-board
  path/builder guard is not bypassed here).

## 5. Evidence artifacts

- `revival/artifacts/phase3f/qt-bridge/physical-requests.json` — real
  physical requests, legacy responses and failure logs.
- `revival/artifacts/phase3f/qt-bridge/kconfig-validation.json` — actual
  pinned Kconfig olddefconfig validation for 15 configs.
- `revival/artifacts/phase3f/qt-bridge/live-validation.json` — live manifest,
  hash, adapter, USB, hotfix and health capture.
- `live-build-1.manifest.json` / `live-build-1.build.log` and
  `live-build-2.manifest.json` / `live-build-2.build.log`.
- `live-hotfix-backup-manifest.json` — deployed overlay backup manifest.
- `frontend-methods-original.js` — real original frontend methods used by the
  patch regression fixture.

## 6. Next gate

The original Generate → Export acceptance for this RC4 system is complete
for the firmware build/export stage. **Do not flash the printer MCU** without
a new explicit owner approval. The printer MCU was not connected/validated in
this stage (`actual_hardware_validated:false`); powering/connecting it and
choosing an approved flash path must be a separate step.
