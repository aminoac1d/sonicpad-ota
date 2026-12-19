# SonicPad Revival — Phase 0C-3 preservation branch

This branch (`phase0c3-hardening`) preserves the sanitized reproducible work for
**Candidate A**: the original Creality SonicPad OS, kernel, vendor UI and
hardware services, plus an independent modern CPython printing runtime.
The work is hardening and physical-test preparation only; it is **not** a
firmware release and no physical device deployment was performed.

## What is here

| Path | Contents |
|---|---|
| `docs/` | Phase 0C-2 baseline reports and the seven Phase 0C-3 reports |
| `tools/` | Reproducible build, probe, lifecycle, physical-test-preparation and verification scripts |
| `tests/` | Portable-shell and QML simulation harnesses (sanitized) |
| `sources/upstream/` | Pinned upstream metadata, requirements and the small python-can sdist |
| `artifacts/phase0c3/` | Selected sanitized evidence: clock results, QEMU/full-system logs, lifecycle self-test, port mapping, firmware-fit result and CORS check |
| `artifacts/phase0c2/` | Selected sanitized baseline evidence referenced by the reports |

## Reports

- [Phase 0C-3 hardening report](docs/PHASE0C3_HARDENING_REPORT.md)
- [Clock compatibility report](docs/CLOCK_COMPATIBILITY_REPORT.md)
- [Extended stability report](docs/EXTENDED_STABILITY_REPORT.md)
- [Runtime lifecycle design](docs/RUNTIME_LIFECYCLE_DESIGN.md)
- [Factory reset recovery](docs/FACTORY_RESET_RECOVERY.md)
- [Physical test plan](docs/PHYSICAL_TEST_PLAN.md)
- [Phase 0C-5 physical attempt report (preflight blocked)](docs/PHASE0C5_PHYSICAL_RUNTIME_REPORT.md)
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
- The physical test is prepared but not executed. Its scripts refuse to run
  without explicit confirmation and never modify vendor startup scripts or
  services.

## Status

- Architecture: Candidate A selected; Debian/Alpine/Buildroot alternatives
  frozen.
- Offline modern runtime, original frontend/backend integration and two-hour
  stability evidence: recorded in the reports.
- The corrected physical runner was rehearsed offline in disposable arm64
  containers with the actual C3 bundle and the device BusyBox shell; see
  `artifacts/phase0c4/` and the Phase 0C-4 report.
- Physical runtime test: corrected and offline-rehearsed, awaiting independent
  review and an explicitly approved test window; **not executed** on hardware.
- Firmware deployment/factory-reset activation: future phase; factory-reset
  recovery strategy is documented.
- Phase 0C-1 physical USB gate remains open until separate physical validation.
