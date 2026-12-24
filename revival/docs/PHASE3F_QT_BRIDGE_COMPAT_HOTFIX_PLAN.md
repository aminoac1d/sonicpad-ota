# Phase 3F — physical vendor Qt bridge compatibility hotfix plan

**Date:** 2026-12-24  
**Branch:** `phase2d/native-builder-corrections`  
**Device:** running RC4 slot B with the validated post-boot hotfix  
**Scope:** repair the physical vendor `qt-browser` `compileConfig` →
local MCU builder path for the original Firmware Tools Generate → Export
workflow. No SonicPad SWU flash and no printer MCU flash.

## 1. Observed failure (captured from the physical SonicPad)

Two real physical Generate attempts were made through the original UI:

| Attempt | Build ID | UI request | Result |
|---|---|---|---|
| 1 — 19:55:38 +0100 | `82e00d38c2be452d9c12bcf89e6866cb` | `Bootloader:"4000"`, `Interface:"USB_PA11_PA12"`, `Clock:"8000000"`, `MCU:"STM32F401"`, `extraOptions:false` | failed in ~20 s; 677 B failure log ending after `make olddefconfig` |
| 2 — 20:37:02 +0100 | `4d61b71f72684dea81cfaf9295b20c36` | `Bootloader:"10000"`, `Interface:"SERIAL_USART1"`, `Clock:"8000000"`, `MCU:"STM32F401"`, `extraOptions:false` | failed in ~19 s; same 677 B `olddefconfig`-only log |

Attempt 2 confirms the problem is not merely wrong UI selection. The vendor
Qt bridge still returned a config that is invalid for pinned Klipper v0.14:

- `CONFIG_LOW_LEVEL_OPTIONS=y` despite `extraOptions:false`;
- legacy `CONFIG_FLASH_START=0x8000000` and `CONFIG_USBSERIAL=y` instead of
  `CONFIG_STM32_FLASH_START_10000=y` / `CONFIG_STM32_SERIAL_USART1=y`;
- `CONFIG_CLOCK_REF_FREQ=` empty and no active clock-reference choice;
- no `CONFIG_STM32_FLASH_START_*` or `CONFIG_STM32_SERIAL_USART1` active.

The Kipper v0.14 builder rejected the effective config in its post-
`olddefconfig` validation (`expected exactly one bootloader selection, got 0`
class of failure); no compiler started, no `klipper.bin`/ELF was published,
and nothing reached `/mnt/exUDISK`.

The original UI's `searchResult()` only treats
`code=="0000" && data.config_url` as success. A builder failed result
(`status:failed`, no `config_url`) is treated as pending, then after 30 polls
the failure branch toasts but never clears `isRequestLoading` or closes
`GenerateFirmDialog`. Polling ends; the spinner stays. The dialog's only
button is **Cancel**.

The RC3/Phase 2 lab used a compatible x86 `MyClass` bridge; the physical
vendor `qt-browser` bridge was an untested physical gate.

## 2. Fix design

### 2.1 Generic legacy-to-modern adapter

Add `revival/tools/phase3f_qt_bridge_compat.py`:

- consumes the exact `compileConfig` request parameters captured from the
  physical UI (`controller`, `MCU`, `Bootloader`, `Clock`, `Interface`,
  `Baud_rate`, `CAN_bus_speed`, `extraOptions`, `GPIO_pins`, USB ids);
- also receives the legacy Qt config text for a cross-check that the bridge
  observed the same MCU/model/core clock (and rejects contradictions);
- resolves values using the `mcu_builder.profiles` tables derived from the
  pinned Klipper v0.14.0 `src/Kconfig` and `src/stm32/Kconfig`:
  all 13 STM32 processor selectors, all bootloader offsets, all clock
  references and all serial/USB/CAN interfaces;
- accepts the raw numeric/name values sent by the physical UI and the
  human-readable aliases used by diagnostics; builds an explicit modern
  config with `CONFIG_STM32_FLASH_START_<offset>=y`,
  `CONFIG_STM32_CLOCK_REF_<ref>=y`, `CONFIG_CLOCK_REF_FREQ=...`, the selected
  interface symbol and baud/CAN frequency;
- uses Kconfig defaults when the request omits optional baud/CAN fields
  (250000 serial, 1000000 CAN) but never invents a missing MCU, bootloader,
  clock or interface;
- rejects missing, unknown, conflicting or ambiguous values; if a raw value
  maps to more than one distinct selector, it fails closed;
- emits low-level symbols only when `extraOptions` is true, with validated
  values for vendor/device/serial/GPIO pins; no F401-specific branch exists.

The mapper is data-driven from `profiles.py`; a regression test parses the
pinned Klipper source archive/Kconfig to verify every mapped model,
bootloader, clock and interface symbol exists and every supported model is
covered.

### 2.2 Request-context relay and builder wrapper (no release-tree edits)

The vendor Qt bridge output cannot carry enough selected context, so the
frontend must relay the original request context along with the legacy
config:

- patch the overlay copy of
  `/usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js` so
  `requestLocalBuild` adds `qt_request:this.qtRequest` to the existing
  `async_complie_klipper` params; the existing `config_text` stays in place;
- add a wrapper launcher `/usr/lib/sonicpad/mcu_builder.service_compat.py`
  in the overlay and point the overlay `sonicpad-builder` init command at it
  instead of `-m mcu_builder.service`; keep the exact argv token
  `mcu_builder.service` in the command line (stripped by the wrapper before
  argparse) so the health supervisor's builder freshness matcher still sees
  the active-release process;
- the wrapper imports the unmodified release builder service and wraps
  `_json_body`: for `async_complie_klipper` requests carrying `qt_request`,
  it runs the adapter, replaces `config_text` with the modern config and
  records the mapping status in `state/qt_bridge_compat.jsonl`; all other
  methods/requests pass through untouched;
- the pinned release tree and archive are never edited; runtime boot
  verification remains intact.

### 2.3 UI failure handling

In the same overlay JS patch:

- `searchResult()` handles `data.status=="failed"` immediately (or the 30-poll
  budget / request error) by clearing `isRequestLoading` and closing
  `GenerateFirmDialog`, toasting the original failure message and logging the
  error;
- `requestLocalBuild` inspects the immediate POST response: a non-`0000`
  response clears the spinner/dialog and reports failure instead of waiting
  for a non-existent build; network errors also fail promptly;
- the success path (generated dialog → Export to USB) is unchanged.

### 2.4 Reversible runtime hotfix deployment

Add `revival/tools/phase3f_qt_bridge_hotfix.py` (approval not required for
deployment itself; no MCU/SWU write):

1. verify target is RC4 slot B (`etc/sonicpad-release runtime=rc4`, root p8)
   and original JS hash equals the captured RC4 file;
2. snapshot all changed overlay files under
   `/mnt/UDISK/sonicpad/hotfix/qt-bridge-<UTC>/` with original hashes/modes;
3. install overlays:
   - `/usr/lib/sonicpad/phase3f_qt_bridge_compat.py`
   - `/usr/lib/sonicpad/mcu_builder.service_compat.py`
   - patched `/usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js`
   - patched `/etc/init.d/sonicpad-builder` (wrapper command)
4. validate hashes/syntax; restart only `sonicpad-builder` and `browser`
   (original UI reload; browser's own init removes its cache);
5. support `status`, `verify`, and `rollback` from snapshot; release tree,
   user data, slot A, SWU files and printer MCU remain untouched.

## 3. Tests

- Fixtures under `revival/artifacts/phase3f/qt-bridge/` contain the real
  physical `compileConfig` requests and the two vendor legacy responses,
  with timestamps/build IDs/failure evidence.
- New `test_phase3f_qt_bridge_compat.py`:
  - both real requests produce valid modern F401 configs with the correct
    bootloader/interface/clock from each request (attempt 1: 16 KiB/USB;
    attempt 2: 64 KiB/USART1) — no F401 hardcode;
  - every supported STM32 model × representative/all bootloader/clock/
    interface options maps to a Kconfig v0.14 symbol and profile;
  - all mapping symbols exist in pinned Klipper v0.14 Kconfig;
  - missing MCU/bootloader/clock/interface, unknown values, duplicate/
    conflicting request keys and legacy-config disagreements raise clear
    errors;
  - low-level fields are emitted only when requested; default baud/CAN values
    follow Kconfig;
  - frontend patch is exact, idempotent, has a fixed original hash and JS
    failure-handling branches are present;
  - hotfix apply/verify/rollback preserves bytes and modes in a disposable
    root.
- Existing Phase 3 and routing-proxy suites must still pass.

## 4. Live validation and stop gate

1. Deploy the reversible overlay hotfix; restart builder and browser only.
2. Confirm RC4 health still `healthy:true`; builder `/health` still reports
   the pinned v0.14.0 builder identity.
3. Owner uses the original UI: select the Ender-3 S1 Plus settings
   (STM32F401, 64KiB bootloader, Serial USART1 PA10/PA9, 8 MHz, low-level off),
   click **Generate**, wait for the generated dialog.
4. Read-only verification of the new build manifest, Kconfig symbols,
   board/profile/clock/interface/version, binary structure, and then guide
   **Export to USB flash drive**; verify `/mnt/exUDISK/klipper.bin` hash equals
   the builder output and manifest hash.
5. **Stop before MCU flashing.** Report generated/exported hashes and evidence;
   require explicit owner approval for a separately selected flash method.

Safety: no additional SonicPad SWU flash; no FEL; no slot A write; no printer
MCU flash; no G-code/motion/heating.
