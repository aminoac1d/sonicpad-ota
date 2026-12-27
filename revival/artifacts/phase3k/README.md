# Phase 3K evidence — native multi-printer restoration on RC7

Report: [PHASE3K_MULTIPRINTER_NATIVE_RESTORATION.md](../../docs/PHASE3K_MULTIPRINTER_NATIVE_RESTORATION.md)

Live evidence is in `live/`. Highlights:

* `13-structured-live-evidence.json` — final installed hashes, registry,
  per-port API/WebSocket state, native Moonraker endpoint responses, status
  daemon output, health, backups.
* `04-api-fluidd-ws.log` — live switch API, Fluidd `/machine/multi_machine`
  on ports 80/8000/8012/8013/8014/7125-7128 and WebSocket JSON-RPC per port.
* `05-batch-guard.log` — offline/mixed/unregistered `multi_print` rejected
  with `4331` before vendor call; batch state and `print_stats` unchanged.
* `06-usb-disconnect-reconnect.log` — USB1 unbind/rebind status transitions
  and recovery via original `restart_klipper_and_mcu`.
* `08-canonical-registration-after-fix.log`,
  `08a-canonical-registration-before-fix.log`, `09-delete-scratch-3.log`,
  `10-failed-canonical-registration-rollback.log` — original registration /
  deletion / rollback workflow and the pre-fix redirect bug.
* `11-post-reboot-validate.log`, `12-final-live-check.log` — full reboot
  persistence, services, APIs, healthy=false for offline registered slot 2.
* `browser-fluidd-evidence.json`, `fluidd-printer-menu-final.png`,
  `fluidd-printer-menu-first.png`, `browser-menu-discovery-first.log` —
  Chromium/Playwright DOM + network evidence. The first discovery log
  records a test-probe click on `Klippy: Shutdown`; disclosure and recovery
  are in the report.
* `01-idle-check.log`, `02-pre-repair-backup-summary.json`,
  `02-pre-repair-backup-manifest.json`, `hotfix-*.json`,
  `overlay-*.json`, `multiprinter-*.json/.log`, `moonraker-compat.log`,
  `health-final.json`.

No multi-MCU hardware test was possible (only one MCU attached). Four-slot
identity/routing and batch safety are covered by
`revival/tools/test_phase3k_multiprinter.py`; real Klipper validation of all
49 ready/migrated catalog presets remains in `../phase3j/`.
