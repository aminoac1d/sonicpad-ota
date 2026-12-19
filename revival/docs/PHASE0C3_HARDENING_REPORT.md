# SonicPad Revival — Phase 0C-3 Hardening and Physical Test Preparation

**Date:** 2026-12-19  
**Architecture:** **Candidate A selected** — original Creality OS, kernel (4.9.191), original UI and hardware services, with an independent modern CPython printing runtime. Debian, Alpine and Buildroot alternatives remain frozen as fallbacks.  
**Scope:** offline hardening, integration/stability, lifecycle prototyping, firmware-fit analysis and preparation of a reversible physical test.  
**Not performed:** no physical device writes, flashing, restarts, package installation, printer commands or hardware experiments; no firmware deployment was begun.

## 1. Executive status

Candidate A is now **hardened offline**:

- `python-can==3.3.4` is resolved from the official sdist, built as a pure-Python wheel, and its dependencies and virtual-CAN functionality are tested.
- Moonraker's prior Linux 4.9 startup failure is resolved: **missing CRNG entropy** in the offline VM caused blocking `getrandom`; with `virtio-rng` and its modules, Klipper/Moonraker reach ready and serve HTTP/WebSocket APIs. This is not a demonstrated 4.9 incompatibility.
- The vendor 4.9.191 `clock_getres` defect is reproduced, characterized and mitigated by a private runtime guard, with simulations showing the guard restores correct asyncio timer scheduling.
- A clean two-hour offline integration run with the modern runtime, original frontend and original vendor backend completed. Exact results are below.
- All four vendor printer-instance port mappings were tested offline with generated per-instance configurations.
- A narrowly scoped localhost CORS proxy resolves the `CXSW-OS-LANG` preflight issue without widening Moonraker access.
- A runtime lifecycle prototype (versioned releases, atomic activation, health verification, automatic rollback, interrupted-install handling, insufficient-space rejection, config preservation) passed its self-test.
- The compressed runtime's firmware-fit question and factory-reset recovery strategy are analyzed and measured.
- The physical test is **prepared but not executed**; its scripts refuse to run without explicit confirmation.

**Readiness verdict:** **CONDITIONAL GO for an approved reversible physical runtime test**, with the clock guard and CORS/procd integration reviewed; **NO-GO for firmware deployment** until a later firmware phase, physical validation and recovery-seed validation are complete. The Phase 0C-1 physical USB gate remains open.

## 2. Scope and constraints

- The physical SonicPad was not modified, restarted, flashed, installed upon or sent printer commands. Read-only device probes were used where stated.
- Original firmware, extracted vendor rootfs, vendor services and hardware interfaces were not replaced.
- The modern runtime remains private under `/mnt/UDISK/sonicpad-runtime` in the design; the test prototype uses isolated paths and ports.
- No credentials, private keys, proprietary binaries or raw device identifiers are published in the sanitized GitHub branch.

## 3. Candidate A decision

The Phase 0C-2 architecture decision is retained: a self-contained modern CPython 3.12.16 runtime with private dependencies, Klipper v0.14.0 and Moonraker v0.11.0 runs alongside the preserved vendor OS/UI. This avoids rebuilding the R818 BSP, kernel drivers, Qt/QML shell or vendor 4.9 kernel. The alternative userspaces were not developed further, as instructed, because no confirmed blocker required reopening them.

## 4. `python-can==3.3.4` resolution

Evidence: [python-can-build.log](../artifacts/phase0c3/python-can-build.log), [python-can-deps-download.log](../artifacts/phase0c3/python-can-deps-download.log), [python-can-deps-install.log](../artifacts/phase0c3/python-can-deps-install.log), [python-can-virtual-test.log](../artifacts/phase0c3/python-can-virtual-test.log), [python-can-lock.txt](../artifacts/phase0c3/proto/reports/python-can-lock.txt).

### 4.1 Prior failure

The previous install failed because `python-can==3.3.4` has **only an sdist** on PyPI; an install constrained with `--only-binary=:all:` cannot select it. This is an upstream packaging characteristic (no wheel), not a kernel/ARM64 incompatibility. PyPI's project API also served no `requires_dist`; the source `setup.py` declares `wrapt~=1.10` and `aenum`, and runtime code also needs `pkg_resources` from setuptools.

### 4.2 Verified artifacts

| Artifact | SHA-256 / result |
|---|---|
| Official sdist `python-can-3.3.4.tar.gz` | `2d3c223b7adc4dd46ce258d4a33b7e0dbb6c339e002faa40ee4a69d5fdce9449` |
| Built wheel `python_can-3.3.4-py2.py3-none-any.whl` | `e34126e212df1304958fd11a4b0455f671c0882ba983d7291b1f646e65046c64` |
| `aenum==3.1.18` | `a109c9d02044187800dedc7a4b4ec18bb2c658c6f076cb75d39d68de06433517` |
| `wrapt==1.17.3` cp312 aarch64 manylinux2014 | `3af60380ba0b7b5aeb329bc4e402acd25bd877e98b3727b0135cb5c2efdaefe9` |
| setuptools | 78.1.1 supplies `pkg_resources` for the 3.12 target |

The wheel is pure Python (`py2.py3-none-any`) and therefore architecture-independent; its dependencies are pinned. The source and metadata are preserved under `sources/upstream/c3/`.

### 4.3 Tests

- Imported `can` successfully under Python 3.12.16 with the device glibc 2.23 / extracted rootfs, and in the C3 runtime container.
- `VALID_INTERFACES` includes `virtual`, `socketcan`, `serial`, `slcan`, `pcan`, `kvaser`, `vector`, etc.
- `Bus(channel='c3-test', interface='virtual')` sent a frame and received the matching frame (`match True`).
- Klipper `serialhdl` and its CAN import path imported without error with the python-can overlay.
- Linux 4.9.228 full-system test also imported python-can and exercised virtual CAN.
- **Physical CAN was not tested.** No CAN hardware or physical MCU was used. `python-can` support is available in the runtime's site overlay, but its use requires a later approved physical CAN test.

## 5. Moonraker Linux 4.9 readiness

Evidence: [qemu49-full-c3-rng-pycan.log](../artifacts/phase0c3/qemu49-full-c3-rng-pycan.log), [qemu49-full-c3.log](../artifacts/phase0c3/qemu49-full-c3.log), [syscall-probe-host-qemu.log](../artifacts/phase0c3/syscall-probe-host-qemu.log), [vendor-kernel-qemu-attempt.log](../artifacts/phase0c3/vendor-kernel-qemu-attempt.log).

### 5.1 Result

A full Debian arm64 Linux **4.9.228** kernel (closest available 4.9 proxy) was booted under QEMU with the device glibc 2.23 and the Python 3.12 runtime. Results:

- Klipper socket appeared at uptime **22.96 s**; Moonraker HTTP `/server/info` ready at **52.38 s** uptime, 28.39 s after Moonraker start.
- `/server/info` returned `klippy_connected=true`, `klippy_state=ready`; `/printer/info` returned `state=ready`.
- HTTP API probes (`server/info`, `printer/info`, objects, gcode store, token, G4, object query) returned 200.
- A 15 s WebSocket probe received **63 responses**, 16 progress-stat notifications, 0 errors; RTT p50 **11.07 ms**, p95 **26.48 ms**.
- `/printer/gcode/script?script=G4%20P100` succeeded; simulated command handling worked.
- python-can virtual CAN was usable in the same VM.
- Non-fatal warnings: Moonraker expects/uses path differences and BusyBox lacks `ip -json -det address` (network-stat parsing); both did not prevent readiness.
- The experiment was then extended to a **600.851 s full-system 4.9.228 soak** of the extended harness inside the VM: 0 WebSocket errors, 0 ping timeouts, 0 G-code errors, one recovered Klipper RESTART, and two expected transient 503s during that restart. Evidence: [qemu49-full-c3-soak.log](../artifacts/phase0c3/qemu49-full-c3-soak.log) and [EXTENDED_STABILITY_REPORT.md](EXTENDED_STABILITY_REPORT.md). This is a 4.9 proxy kernel, not vendor 4.9.191.

### 5.2 Root cause of the prior 120 s failure

The earlier offline VM had no CRNG/entropy source and no preseeded RNG modules. Python/Moonraker startup could block in `getrandom`; the 120 s timeout was a **configuration/entropy deficiency in the offline test**, not proof of 4.9 kernel incompatibility or emulation speed alone. Loading `rng-core`, `virtio`, `virtio_ring`, `virtio_pci` and `virtio-rng` (entropy_avail reached 1089) and adding the virtio-rng device produced the successful result above. The first fixed run with a preseeded UUID but still no RNG also stalled; this confirms entropy was the blocking condition.

### 5.3 Syscall compatibility evidence

On 4.9.228 the syscall probe found `statx`, `rseq`, `io_uring_setup`, `pidfd_open`, `clone3`, `openat2`, `epoll_pwait2` and `futex_waitv` returning `ENOSYS`; `memfd_create` supported (EFAULT with a null path as expected); `epoll_create1`, `eventfd`, `timerfd`, sockets and non-blocking `getrandom` worked. The tested CPython 3.12/Moonraker runtime did not require the missing newer syscalls. `getrandom` without `GRND_NONBLOCK` can block when no CRNG exists, which is the failure mode above.

### 5.4 Vendor kernel 4.9.191 emulation feasibility

The vendor kernel (`artifacts/phase0c3/vendor-kernel-4.9.191.bin`, 10,962,952 bytes) was extracted from the official Android boot image. Its config includes the sunxi console but no PL011/8250, no virtio-mmio and no semihosting. QEMU has no R818 machine, no sunxi UART device and no QEMU `virt` path for this kernel's console; a boot attempt produced no serial output and timed out. **Exact vendor-kernel emulation is not practical on QEMU virt without a custom machine model or a rebuilt/emulation-oriented kernel.** The Debian 4.9.228 VM is therefore a 4.9 proxy, not proof of the vendor kernel. Physical 4.9.191 validation remains a readiness condition.

## 6. Clock and timer reliability

See [CLOCK_COMPATIBILITY_REPORT.md](CLOCK_COMPATIBILITY_REPORT.md) for full details and evidence.

- The defect is an unreliable `clock_getres` result for dynamic clocks on vendor 4.9.191/glibc 2.23, not a coarse 1 ms or 10 ms monotonic clock. `clock_gettime` and actual timing measurements are sane (2.083 µs minimum spin delta; 1 ms sleep median 1.064891 ms; 1 s sleep 1.001133166 s).
- A private runtime `sitecustomize.py` clamps only invalid `time.get_clock_info` resolutions for `monotonic`/`perf_counter` to 1e-9, with a >1 ms invalid threshold. It does not modify system Python or the kernel.
- A shim returning a 1 s resolution for dynamic clocks made asyncio fire 0.2/0.5/1.0 s timers at ~0.21 s each without the guard; with the guard the measured times were 0.2103/0.5075/1.0074 s. It is inert under a normal clock.
- WebSocket heartbeat/reconnect/timeout and host-simulator printing traffic were exercised by the stability harness. A combined qemu-user runtime test under the 1 s clock shim + guard confirmed `loop._clock_resolution=1e-09` and completed 75 s with 0 WebSocket errors, 0 ping timeouts, 0 G-code errors and 1 recovered Klipper restart. Evidence: [guard-runtime-summary.json](../artifacts/phase0c3/clock/guard-runtime-summary.json).

## 7. Extended integration and stability

See [EXTENDED_STABILITY_REPORT.md](EXTENDED_STABILITY_REPORT.md) for full methodology, counts, errors, RTTs, resource samples and four-instance probe evidence.

The clean two-hour run ended `completed` with **7201.167 s** wall time. Key
results: 24 WebSocket connections, 23 forced reconnects, **0 WebSocket errors**,
**0 ping timeouts**, 456 pings/pongs, 7224 WebSocket requests/7200 responses,
8359 HTTP requests, 477 G-code commands (**0 G-code errors**), 2 expected
timeout exercises, and 1 Klipper RESTART that recovered. Three errors occurred
only during that controlled RESTART (one subscription 503 and two HTTP 503s
`Klippy Host not connected`); there were no errors in steady state. WebSocket
RTT p50/p95 were 4.846/28.479 ms; HTTP RTT p50/p95 were 14.319/164.03 ms. The
original QML/web frontend and vendor Django backend stayed up for the full run.
See [EXTENDED_STABILITY_REPORT.md](EXTENDED_STABILITY_REPORT.md) for full counts
and limitations.

## 8. CORS and service management

### 8.1 `CXSW-OS-LANG` CORS

The original `fluidd-pad-new` frontend sends the custom `CXSW-OS-LANG` request header; stock Moonraker v0.11.0 rejects that header in its CORS preflight. The final compatibility proxy:

- listens only on **127.0.0.1:7125** inside the frontend's process boundary;
- returns the decisive `Access-Control-Allow-Origin` only for `http://127.0.0.1:8000` and `http://localhost:8000`;
- includes `CXSW-OS-LANG` in allowed headers for those origins only;
- does **not** add CORS headers or bypass Moonraker authorization on non-OPTIONS requests;
- leaves Moonraker's trusted-client/CORS/authentication controls in place.

Validated with `nginx -t` and a temporary nginx instance: allowed-origin preflight returned 204 with `Access-Control-Allow-Origin: http://127.0.0.1:8000` and the custom header; a disallowed origin received 204 without `Access-Control-Allow-Origin`; a real GET returned Moonraker's JSON with the allowed origin header. Evidence: [cors-proxy-narrowed-test.log](../artifacts/phase0c3/cors-proxy-narrowed-test.log), [nginx-moonraker-cors.conf](../tests/portable-shell/nginx-moonraker-cors.conf), [c3_cors_proxy_test.sh](../tools/c3_cors_proxy_test.sh).

### 8.2 procd compatibility

The vendor uses OpenWrt `procd` (`USE_PROCD=1`, `procd_set_param command/env/oom_adj`), not systemd. Prepared sample units under [artifacts/phase0c3/procd](../artifacts/phase0c3/procd) use `respawn 3600 5 0`, private site paths, `provider: none`, and loopback/test-port scope. Both samples pass the device BusyBox ash syntax check; **they were not installed or run**. A production watchdog/reload action for automatic rollback remains future integration work.

## 9. Runtime lifecycle prototype

See [RUNTIME_LIFECYCLE_DESIGN.md](RUNTIME_LIFECYCLE_DESIGN.md). The prototype under [tools/c3_lifecycle.py](../tools/c3_lifecycle.py) supports versioned releases, symlink activation, rollback, checksum verification, free-space checks, health-verified update with automatic rollback, stale-staging cleanup, and preservation of `config/`/`data/`.

The self-test reports **16/16 passing** checks, including offline install, atomic activation, manual rollback, health failure/automatic rollback, config sentinel preservation, insufficient-space rejection, checksum mismatch rejection, stale staging cleanup and an attempted SIGKILL interruption. Evidence: [lifecycle-selftest.json](../artifacts/phase0c3/lifecycle-selftest.json). A real C3 bundle (SHA-256 `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`, 9,962 members, 244,666,690 bytes uncompressed / 74 MiB compressed) was also installed and activated offline through the lifecycle tool (`c3-20261219`); extraction succeeded with the safe-extract path and status reported the expected manifest. Evidence: [lifecycle-real-test.log](../artifacts/phase0c3/lifecycle-real-test.log).

## 10. Factory reset and firmware fit

See [FACTORY_RESET_RECOVERY.md](FACTORY_RESET_RECOVERY.md).

- `recovery.sh all` runs `rm -rf /mnt/UDISK/*` and `rm -rf /overlay/*`; UDISK and overlay cannot be assumed to survive.
- Rootfs partitions are 512 MiB each; the official 54.20 rootfs squashfs image is 391.76 MiB; the vendor `klipper` + `klippy-env` + `moonraker` + `moonraker-env` components total about 209 MiB uncompressed.
- A concrete squashfs fit experiment was run with the compressed runtime archive and vendor Klipper/Moonraker components removed. Rebuilt baseline: **410,796,032 B (391.77 MiB)**; replacement with C3 runtime archive: **461,590,528 B (440.21 MiB)**; both fit the **536,870,912 B (512 MiB)** partition, with **~71.8 MiB** headroom in the replacement image. Evidence: [fit-results.json](../artifacts/phase0c3/rootfs-fit/fit-results.json). The added compressed runtime is 74 MiB; this is a measured size-feasibility result, not a flashable/boot-tested firmware image.
- The only reset-safe storage without external media is `/rom`; a future firmware-seed design is documented and is not yet installed or flashed.

## 11. Physical test preparation

[PHYSICAL_TEST_PLAN.md](PHYSICAL_TEST_PLAN.md) is prepared and **not executed**. **Phase 0C-4 supersedes the Phase 0C-3 physical runner and plan for execution:** the corrected fixed-root/fixed-hash runner, monitor, rollback and offline rehearsal are documented in [PHASE0C4_PHYSICAL_RUNNER_REHEARSAL_REPORT.md](PHASE0C4_PHYSICAL_RUNNER_REHEARSAL_REPORT.md). The following Phase 0C-3 description is retained as historical preparation context.

The following historical Phase 0C-3 script properties are retained for context; use the corrected Phase 0C-4 runner for execution:

- make no writes during preflight;
- use isolated loopback port 17125 and a test-local Unix socket;
- use the Klipper `-d` host-simulator dictionary and generated test configs with no `/dev/tty`, serial, CAN, GPIO or real MCU paths;
- redirect `HOME`, `TMPDIR` and `XDG_CACHE_HOME` under the test directory;
- preserve stock services, startup scripts and configs;
- check memory, UDISK space, port availability, SWUpdate activity and bundle hash;
- require `C3_PHYSICAL_TEST_CONFIRM=YES` to run and `C3_CONFIRM_ROLLBACK=YES` for manual rollback;
- stop only test PIDs whose `/proc/<pid>/cmdline` references the test root, with a manual rollback helper and exact instructions.

Scripts were syntax-checked with the extracted device BusyBox ash. No physical execution was performed.

## 12. Project preservation

- **Sanitized public preservation branch:** `phase0c3-hardening` in
  [`aminoac1d/sonicpad-ota`](https://github.com/aminoac1d/sonicpad-ota/tree/phase0c3-hardening).
  It contains the sanctioned reports, build/probe scripts, test harnesses and
  selected sanitized evidence. It excludes original firmware, extracted vendor
  rootfs/components, raw device identifiers, credentials, private keys,
  proprietary AES material and the encrypted private archive.
- **Private evidence archive:** maintained outside the public branch, encrypted
  with a separately held passphrase, with verified SHA-256 hashes. The exact
  archive hash, passphrase location and current branch commit are reported in
  the Phase 0C-3 final delivery and are not published in this branch.
- The branch is a dedicated preservation branch; no change was made to the
  repository's default branch.

## 13. Resource usage

Device baseline (Phase 0C-2, read-only): 2,030,720 kB RAM, 1,476,208 kB
`MemAvailable`, 0 swap; `/mnt/UDISK` 5.7 GiB free; `/overlay` 261.3 MiB free;
`/rom` 415.5 MiB / 100%. Existing service RSS sample sum: 733.5 MB across 26
processes; four stock Moonraker processes 34.7–36.8 MB each, Klippy 24.5 MB,
QtWebEngine 166.1 MB, qt-browser 99.7 MB, Django workers 74.9/45.4/35.8 MB.

Phase 0C-3 two-hour run (Docker/emulation; 225 samples/container): `sp-runtime`
CPU mean 8.75% / p95 17.72%, memory mean 164.13 MiB / max 211.1 MiB; `sp-ui`
CPU mean 20.41% / p95 27.41%, memory mean 243.0 MiB / max 306.6 MiB;
`sp-backend` CPU mean 49.26% / p95 102.69% (multi-core qemu-user percentages
can exceed 100%), memory mean 320.94 MiB / max 463.8 MiB. These are emulation
measurements, not target-hardware power/CPU use; no swap pressure was observed.
Compressed C3 runtime bundle: 74 MiB (SHA-256
`b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`).

## 14. Unresolved blockers and readiness

1. **Physical 4.9.191 validation** — the C3 runtime must be run on actual hardware; the Debian 4.9.228 VM is only a proxy. Clock guard behavior on the vendor kernel must be recorded.
2. **Physical CAN** — python-can is resolved and virtual CAN works, but CAN hardware compatibility is untested.
3. **Automatic rollback integration** — the lifecycle state machine is self-tested and real-bundle extraction/activation is verified offline, but a procd/watchdog reload path and live health-driven rollback on the device are not yet validated.
4. **Firmware recovery seed** — the fit experiment supports feasibility, but no firmware image with the seed is built, signed, flashed or boot-tested; factory-reset recovery is therefore documentation + offline seed experiment only.
5. **Physical USB installation** — Phase 0C-1 gate remains open; no USB gadget/hardware installation was attempted.
6. **Physical test execution** — prepared only. Requires explicit approval, bundle hash and an operator test window.
7. **Firmware deployment** — not started and not authorized by this phase.

**Readiness:** conditional GO for a reversible physical runtime test without firmware deployment; NO-GO for firmware deployment until the blockers above are addressed in later phases.

## 15. Deliverables and evidence index

- [CLOCK_COMPATIBILITY_REPORT.md](CLOCK_COMPATIBILITY_REPORT.md)
- [EXTENDED_STABILITY_REPORT.md](EXTENDED_STABILITY_REPORT.md)
- [RUNTIME_LIFECYCLE_DESIGN.md](RUNTIME_LIFECYCLE_DESIGN.md)
- [FACTORY_RESET_RECOVERY.md](FACTORY_RESET_RECOVERY.md)
- [PHYSICAL_TEST_PLAN.md](PHYSICAL_TEST_PLAN.md)
- [PROJECT_STATE.md](PROJECT_STATE.md)
- Tools and harnesses: `tools/`, `tests/portable-shell/`; selected sanitized evidence under `artifacts/phase0c3/` and `artifacts/phase0c2/` on the preservation branch.
- Private evidence archive: external encrypted archive with verified hashes; not in the public branch. Its SHA-256 and separately stored passphrase location are reported in the final delivery notes.

