# Sanitized evidence (Phases 0C-2 to 0C-5, Phase 1, Phase 2, Phase 2B, Phase 2C and Phase 2D)

This directory contains selected small, sanitized evidence referenced by the
reports. It deliberately omits:

- firmware and runtime binary bundles;
- extracted vendor rootfs/component trees;
- raw device baselines/process captures containing device identifiers, MAC
  addresses or network details;
- the private encrypted evidence archive and its passphrase/key.

Selected C2 evidence under `../phase0c2/` contains clock probes, kernel config,
QEMU logs, frontend preheat text, WebSocket probes and dependency lock reports.
Some report links point to raw evidence kept in the private archive; those links
are intentionally not resolvable from this public branch.

Key sanitized evidence included here:

- `qemu49-full-c3-rng-pycan.log` — full-system 4.9.228 startup/API/WS results;
- `qemu49-full-c3-soak.log` — full-system 4.9.228 extended soak (added after the run);
- `clock/` — shim source, guard source, asyncio and guard-runtime results;
- `lifecycle-selftest.json` — 16/16 lifecycle self-test;
- `rootfs-fit/fit-results.json` — squashfs firmware-fit measurement;
- `device-partitions.txt` — partition sizes only;
- `cors-proxy-narrowed-test.log` — allowed/disallowed-origin CORS test;
- `four-port-instance-probe.log` — four printer-instance mapping test;
- `../phase0c4/device-readiness-summary.json` — read-only device memory, disk and stock-service observations;
- `../phase0c4/rehearsal/` — disposable-offline rehearsal driver files and `results/` for the corrected physical runner (11 scenarios, 87 checks);
- `../phase0c5/` — Phase 0C-5 evidence: the first preflight false-positive failure and the final successful 600-second isolated physical runtime test (sanitized runner console, monitor summary/analysis, final logs, preflight/hash/config/cleanup verification); see the Phase 0C-5 report;
- `out/run2h/` — final two-hour integration summary and progress series;
- `run2h-resource-monitor-clean.csv` — cleaned resource samples;
- `phase1/` — Phase 1 hash manifests for the raw backup set, encrypted vault and official recovery resources (no raw device bytes or keys);
- `phase2/` — Phase 2 sanitized MCU-family summary, build-result hashes, source-version comparison, UI component hashes and prebuilt firmware filename inventory (no firmware binaries).
- `phase2b/` — Phase 2B original-UI screenshots, UI flow/hash summary, 15-test log, 38-profile coverage results and storage measurements (no firmware binaries or raw device data).
- `phase2c/` — Phase 2C UI evidence/screenshots, 19-test and proxy-test logs, firmware size/map comparison, ARM64 36/38 coverage and failure logs, combined rootfs fit/regeneration evidence and native rehearsal (no firmware binaries or raw device data).
- `phase2d/` — Phase 2D sanitized offline rehearsal matrix (12/12), successful rehearsal build summary, single physical build measurements/continuity record and rehearsal-vs-physical build comparison (no firmware binaries, device identifiers, hostname, IP or credentials).

Run the source/build/test scripts under `tools/` and `tests/` with the pinned
versions and hashes in `sources/upstream/`; do not deploy anything without a
separate approved physical/firmware phase.
