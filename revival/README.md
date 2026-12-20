# SonicPad Revival — Phase 1 preservation and recovery engineering

This branch (`phase0c3-hardening`) preserves the sanitized reproducible work for
**Candidate A**: the original Creality SonicPad OS, kernel, vendor UI and
hardware services, plus an independent modern CPython printing runtime.
Phase 0C-5 completed one isolated physical runtime validation. Phase 1 adds
complete read-only device preservation, encrypted backup verification, official
recovery-resource verification and recovery/integration planning.
The work is **not** a firmware release: no firmware deployment, restore,
flashing, service cutover or persistent installation occurred.

## What is here

| Path | Contents |
|---|---|
| `docs/` | Phase 0C-2 baseline reports and the seven Phase 0C-3 reports |
| `tools/` | Reproducible build, probe, lifecycle, physical-test-preparation and verification scripts |
| `tests/` | Portable-shell and QML simulation harnesses (sanitized) |
| `sources/upstream/` | Pinned upstream metadata, requirements and the small python-can sdist |
| `artifacts/phase0c3/` | Selected sanitized evidence: clock results, QEMU/full-system logs, lifecycle self-test, port mapping, firmware-fit result and CORS check |
| `artifacts/phase0c2/` | Selected sanitized baseline evidence referenced by the reports |
| `artifacts/phase0c4/` | Offline runner-rehearsal harness and results |
| `artifacts/phase0c5/` | Sanitized evidence for the failed first preflight attempt and the successful Phase 0C-5 physical runtime test |
| `artifacts/phase1/` | Sanitized Phase 1 hash manifests for the raw backup set, encrypted vault and official recovery resources |

## Phase 1 reports

- [Device storage map](docs/DEVICE_STORAGE_MAP.md) — eMMC/PARTITION geometry, filesystem roles, A/B slots and persistent data.
- [Backup verification report](docs/BACKUP_VERIFICATION_REPORT.md) — read-only acquisition, SHA-256 manifests, offline validation, encryption/decryption checks and live-consistency limits.
- [Stock recovery guide](docs/STOCK_RECOVERY_GUIDE.md) — verified official Creality recovery/update resources and documented procedures; not executed.
- [Legacy recovery plan](docs/LEGACY_RECOVERY_PLAN.md) — existing V1.11.04 preservation and recovery decision tree.
- [Printer integration plan](docs/PRINTER_INTEGRATION_PLAN.md) — Ender-3 S1 Plus/MCU compatibility and reversible plan.
- [Project state](docs/PROJECT_STATE.md) — current Phase 1 state and outstanding engineering corrections.

## Reports

- [Phase 0C-3 hardening report](docs/PHASE0C3_HARDENING_REPORT.md)
- [Clock compatibility report](docs/CLOCK_COMPATIBILITY_REPORT.md)
- [Extended stability report](docs/EXTENDED_STABILITY_REPORT.md)
- [Runtime lifecycle design](docs/RUNTIME_LIFECYCLE_DESIGN.md)
- [Factory reset recovery](docs/FACTORY_RESET_RECOVERY.md)
- [Physical test plan](docs/PHYSICAL_TEST_PLAN.md)
- [Phase 0C-5 physical runtime report](docs/PHASE0C5_PHYSICAL_RUNTIME_REPORT.md)
- [Phase 0C-4 runner corrections and rehearsal](docs/PHASE0C4_PHYSICAL_RUNNER_REHEARSAL_REPORT.md)
- [Project state](docs/PROJECT_STATE.md)
- Phase 0C-2 context: [runtime report](docs/PHASE0C2_RUNTIME_REPORT.md),
  [compatibility matrix](docs/RUNTIME_COMPATIBILITY_MATRIX.md),
  [resource budget](docs/RESOURCE_BUDGET.md),
  [reproducible build](docs/REPRODUCIBLE_BUILD.md)

## Sanitization and privacy

This public branch deliberately does **not** contain:

- original Creality firmware images, extracted proprietary rootfs trees or
  vendor binary components;
- raw device evidence that includes device identifiers, MAC addresses, network
  details, credentials or private keys;
- the private encrypted evidence archive or its passphrase/key.

Those materials are maintained separately in a private encrypted archive with
verified hashes. No credentials or private keys are present in this branch.
Reports may link to raw evidence held in that private archive; those links are
intentionally not resolvable from this sanitized branch.

## Reproducibility notes

- Runtime artifacts use the pinned Python 3.12.16, Klipper v0.14.0 and
  Moonraker v0.11.0 metadata under `sources/upstream/`.
- `python-can==3.3.4` is resolved from its official sdist (not a binary wheel);
  see the hardening report and `artifacts/phase0c3/python-can-*` logs for the
  wheel hash, dependencies and virtual-CAN test.
- The clock guard is private to the modern runtime under
  `site/guard/sitecustomize.py`; original system Python and kernel are not
  modified.
- One approved 600-second isolated physical runtime validation completed in
  Phase 0C-5. Its scripts refuse to run without explicit confirmation and never
  modify vendor startup scripts or services unless explicitly authorized; the
  completed test left stock services and configuration unchanged.
- Phase 1 backup tools under `tools/c3_phase1_*.py` use explicit host/key/path
  arguments or environment variables. Raw device content, encryption keys and
  the encrypted vault are not in this branch.

## Status

- Architecture: Candidate A selected; Debian/Alpine/Buildroot alternatives
  frozen.
- Offline modern runtime, original frontend/backend integration and two-hour
  stability evidence: recorded in the reports.
- The corrected preflight update-detection logic and offline regression/rehearsal
  results are preserved in `artifacts/phase0c4/` and the Phase 0C-4 report.
- **Physical runtime test: PASS** — one approved 600-second isolated validation
  completed with stock services/configuration preserved; see the Phase 0C-5
  report. Firmware deployment was not performed and remains a future phase.
- **Phase 1 preservation: complete** — read-only full-device backup, encrypted
  vault, decryption/restoration checks, storage map, official recovery-resource
  verification and printer-integration planning are recorded in the Phase 1
  reports. No restore or flash was attempted; RPMB was unreadable and is an
  explicit gap.
- The device's A/B slots both contain the custom V1.11.04 rootfs; there is no
  stock fallback slot. The V1.11.04 image is not an official supported
  PhoenixSuit image.
- Firmware deployment/factory-reset activation: future phase; factory-reset
  recovery strategy is documented.
- Phase 0C-1 physical USB gate remains open until separate physical validation.
