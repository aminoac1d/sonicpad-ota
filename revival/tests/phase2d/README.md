# Phase 2D tests

`phase2d-bad.config` is the deliberate compile-failure config (STM32F042 with a
small flash budget) used to exercise the worker's safe failure path. The
successful config is the reviewed Phase 2B
`../phase2b/configs/stm32f401-64k-usart1.config`.

The Phase 2D host orchestrator exposes the offline scenario driver:

```text
phase2d_host.py --execute --confirm-execute <token> --offline-rehearsal \
  --test-scenario <scenario> --host <isolated-test-ssh> ...
```

Scenarios exercised through the final orchestrator in an isolated ARM64 vendor
rootfs/Dropbear chroot under QEMU, using the real C3 runtime archive and real
Phase 2C builder:

| Scenario | Required outcome |
|---|---|
| `success` | STM32F401 build/export succeeds; cleanup and config continuity verified |
| `missing-runtime` | Manifest rejects the absent `runtime.tar.gz`; cleanup |
| `invalid-hashes` | Bundle hash mismatch is refused before build |
| `compile-failure` | Deliberate STM32F042 build failure is contained and cleaned |
| `memory-threshold` | Low available-memory fixture aborts before build |
| `thermal-threshold` | High-temperature fixture aborts before build |
| `active-firmware-update` | Pending update state aborts before build |
| `stock-loss` | Stock process/port loss is detected and the build is aborted |
| `ssh-disconnect` | Transport loss is recovered; owned root and processes removed |
| `interrupt-build` | Signal interruption terminates the worker and cleans up |
| `existing-dir` | Pre-existing root path is refused and preserved |
| `ownership-mismatch` | Wrong-token marker is refused; cleanup does not delete |

The rehearsal also used external sentinel files to verify no out-of-root writes
and checked that no owned roots or owned processes remained. Sanitized results
are in [../../artifacts/phase2d/](../../artifacts/phase2d/); the full analysis
is in [../../docs/PHASE2D_NATIVE_BUILDER_REPORT.md](../../docs/PHASE2D_NATIVE_BUILDER_REPORT.md).
Test-only mock services, fixtures and the private ARM64 rootfs are not
committed to this branch.
