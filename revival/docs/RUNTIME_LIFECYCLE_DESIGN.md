# SonicPad Revival — Phase 0C-3 Runtime Lifecycle Design

**Date:** 2026-12-19  
**Status:** Offline prototype implemented and self-tested; not installed on the SonicPad.  
**Related:** [PHASE0C2_RUNTIME_REPORT.md](PHASE0C2_RUNTIME_REPORT.md), [PHASE0C3_HARDENING_REPORT.md](PHASE0C3_HARDENING_REPORT.md), [FACTORY_RESET_RECOVERY.md](FACTORY_RESET_RECOVERY.md), [PHYSICAL_TEST_PLAN.md](PHYSICAL_TEST_PLAN.md).

## 1. Layout

```text
/mnt/UDISK/sonicpad-runtime/
  releases/
    <version>/                     immutable runtime release (python, site,
                                   klipper, moonraker, config template, ...)
  current -> releases/<version>    active release
  previous -> releases/<version>   last active release
  config/                          operator configuration; never modified by install
  data/                            logs, gcodes, Moonraker database; never modified
  .staging-* / .extract-*          temporary directories, cleaned on failure
```

The vendor trees (`/usr/share/klipper`, `/usr/share/klippy-env`, `/usr/share/moonraker`, `/usr/share/moonraker-env`, `/usr/share/creality-env`, `/etc/init.d/*`, `/usr/lib`, `/lib`) are never part of a release and are never changed by lifecycle operations.

Prototype implementation: [tools/c3_lifecycle.py](../tools/c3_lifecycle.py).  
Self-test: [tools/c3_lifecycle_selftest.py](../tools/c3_lifecycle_selftest.py), result [lifecycle-selftest.json](../artifacts/phase0c3/lifecycle-selftest.json).

## 2. Operations

### 2.1 Offline install

```sh
python3 tools/c3_lifecycle.py install <root> <bundle.tar.gz> <version> \
  --sha256 <expected> --strip-top
```

- Validates the version string and rejects an already-existing release.
- Verifies the archive SHA-256 when `--sha256` is supplied.
- Reads the archive’s uncompressed size and refuses if free space is below
  `max(min_free_bytes, uncompressed_size + reserve_bytes)` (default reserve 32 MiB).
- Extracts into a temporary directory, moves contents into a `.staging-<version>` directory, writes a release manifest (`archive`, SHA-256, uncompressed size, member count, UTC installed time), fsyncs, and atomically renames staging to `releases/<version>`.
- On any failure, the staging/temporary directories are removed and `current` is untouched.
- It never touches `config/` or `data/`.

There is no network access in this step; the bundle is a local file.

### 2.2 Activation

```sh
python3 tools/c3_lifecycle.py activate <root> <version>
```

- Verifies the release directory exists.
- Writes temporary symlinks and uses `os.replace()` to switch `previous` and `current`.
- On ext4 the symlink rename is atomic per link. The pair of link updates is not a single transaction: a power loss between them can leave `previous` and `current` inconsistent. The design therefore treats `current` as authoritative and falls back to a known-good directory only after checking that the target exists.
- The directory fsync is attempted after the switch.
- The running service must be reloaded/restarted to use the new `current` target. The lifecycle tool does not silently restart vendor services.

### 2.3 Manual rollback

```sh
python3 tools/c3_lifecycle.py rollback <root>
```

Switches `current` back to the `previous` release and makes the former current the new `previous`. The failed release remains in `releases/` for diagnosis; it is not deleted automatically.

### 2.4 Health-verified update and automatic rollback

```sh
python3 tools/c3_lifecycle.py update <root> <bundle.tar.gz> <version> \
  --sha256 <expected> --url http://127.0.0.1:17125/server/info --reload '<reload command>'
```

Update performs:

1. offline install of the new release;
2. activation;
3. optional reload command;
4. repeated health checks;
5. if health fails (or reload fails), automatic rollback to the previous release, reload, and health verification of the rollback target;
6. failure of rollback is reported as an error and left for the operator.

Health check behavior:
- URL checks require HTTP 200, JSON `result.klippy_connected == true`, and `result.klippy_state == "ready"`. The production reload/health command must also verify `/printer/info` if printer readiness, not merely Moonraker connectivity, is the acceptance criterion.
- A command health check requires exit code 0.
- The test matrix exercised both success and deliberate health failure.

For the actual SonicPad, a small watchdog/procd integration is needed to restart the service between activation and health check. That integration is designed but **not installed** in this phase; the prototype tests the lifecycle state machine with controlled processes/health commands. A production service manager action is required before the automatic rollback claim can be made on live hardware.

### 2.5 Cleanup

```sh
python3 tools/c3_lifecycle.py cleanup <root>
```

Removes stale `.staging-*`, `.extract-*`, and pending `.current.tmp.*`/`.previous.tmp.*` entries without changing active symlinks. This is safe after an interrupted install.

## 3. Crash and interruption handling

- **Interrupted install:** current remains on the previous release; a staging or extract directory may remain; preflight/lifecycle fails closed if a version exists; `cleanup` removes stale directories. The self-test created a stale staging tree and separately killed an in-progress install; current stayed unchanged and cleanup removed the partial release.
- **Interrupted activation:** the atomic link replacement means each individual link is either old or new; fsync reduces persistence risk. Because `current` is authoritative, a stale pending link is ignored and cleaned by `cleanup`.
- **Health failure after activation:** `update` rolls back automatically if a previous release exists; reload failure is treated the same as health failure after the reload command returns nonzero.
- **Insufficient space:** checked before extraction; no release/current change occurs.
- **Checksum failure:** rejected before extraction.

## 4. Configuration and data preservation

- `config/` and `data/` are sibling directories, not under `releases/<version>`. Install, activation, rollback, and cleanup never delete them.
- In the self-test a sentinel `config/printer.cfg` remained byte-identical after multiple installs, activations, rollbacks, and failed/successful updates.
- A release may contain **default configuration templates** under its own tree; the runtime launcher must point to `root/config` for user configuration. The prototype launcher uses separate test config paths; this wiring is a remaining integration step for the physical installation.

## 5. Self-test evidence

[lifecycle-selftest.json](../artifacts/phase0c3/lifecycle-selftest.json) reports **16/16 checks passing**:

- offline install and SHA-256 acceptance;
- activation and status;
- install B + activate, manual rollback;
- update with health failure → automatic rollback to A;
- update with health success;
- config sentinel preserved;
- insufficient-space rejection;
- checksum-mismatch rejection;
- stale staging detection and cleanup;
- interrupted install (`SIGKILL` attempt) leaves current unchanged and no partial release;
- cleanup removes stale staging.

The test uses deterministic synthetic release archives and a shell health command so it exercises the lifecycle state machine without needing to stop production services. In addition, the real C3 bundle (SHA-256 `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`, 9,962 members, 244,666,690 bytes uncompressed) was installed and activated offline with the same tool as release `c3-20261219`; the safe extraction and manifest/status path succeeded. Evidence: [lifecycle-real-test.log](../artifacts/phase0c3/lifecycle-real-test.log). A real process/health integration test on the target and the procd watchdog path remain scheduled for the physical-test window.

## 6. Procd integration

The SonicPad uses OpenWrt `procd`, not systemd. Vendor service scripts use `USE_PROCD=1` and `procd_set_param command/env/oom_adj`. Prepared sample units are under [artifacts/phase0c3/procd](../artifacts/phase0c3/procd):

- `sonicpad_klipper_modern`
- `sonicpad_moonraker_modern`

They use `respawn 3600 5 0` and keep the runtime under UDISK. They were syntax-checked with the device's BusyBox ash and are **not installed**. The sample Moonraker unit uses the private guard/site paths and kills only its own service instance when stopped.

Moonraker's `[machine] provider` must be `none` on this target (no systemd D-Bus/supervisord); service lifecycle is owned by procd and the external lifecycle/health runner. Moonraker's built-in start/stop/reboot endpoints are therefore disabled. A production health watchdog that calls the lifecycle rollback path after procd respawn failures is future integration work; the current prototype demonstrates the release/activation/rollback state machine.

## 7. Rollback and version-pinning rules

- Pin release identity to archive SHA-256 and a manifest; keep the manifest with the release.
- Do not overwrite an existing release directory; install a new version name and activate it.
- Keep at least the previous release until a physical test or observation window passes.
- Version the private runtime Python/site packages together with Klipper/Moonraker; `c_helper.so` and the matching dictionary must be part of the same release.
- Store a current and previous symlink; the operator can roll back by setting `current` to the previous release and restarting only the modern services. Stock services are never stopped by lifecycle operations.

## 8. Remaining integration work

1. Wire a real service start/reload/stop action to lifecycle activation and health checks (procd/watchdog).
2. Test actual runtime process activation/health/rollback with the real bundle on the target (bundle extraction and lifecycle activation are already verified offline).
3. Decide whether `/mnt/UDISK/sonicpad-runtime` is the final path or a versioned directory is chosen, and how it interacts with factory-reset recovery.
4. Add retention/pruning policy for old releases and logs; do not delete the only known-good release.
5. Validate automatic rollback on the physical device with a controlled failure injection and no stock service modification.
