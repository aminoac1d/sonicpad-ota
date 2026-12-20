# SonicPad Revival — Project State (Phase 0C-5)

**Date:** 2026-12-20  
**Architecture:** Candidate A selected — original Creality OS/kernel/UI/hardware services + independent modern CPython runtime.  
**Alternatives:** Debian, Alpine and Buildroot frozen as fallbacks; not developed further without a confirmed blocker.  
**Phase verdict:** One approved 600-second reversible isolated physical runtime validation **completed successfully** on the SonicPad. CPython 3.12.16, the pinned Klipper/Moonraker runtime, clock guard, HTTP/WebSocket and cleanup were validated; stock services/configuration were unchanged. Firmware deployment not started.

## 1. Current technical state

| Area | State |
|---|---|
| Original OS/kernel | Linux 4.9.191 aarch64; no kernel, glibc, system Python or vendor service modification |
| Modern runtime | CPython 3.12.16, Klipper v0.14.0, Moonraker v0.11.0, private python-can overlay and clock guard |
| `python-can==3.3.4` | Resolved from official sdist (SHA-256 `2d3c223b7adc4dd46ce258d4a33b7e0dbb6c339e002faa40ee4a69d5fdce9449`), pure-Python wheel built; virtual CAN and Klipper CAN import tested; physical CAN untested |
| Moonraker Linux 4.9 | Full-system Debian 4.9.228 QEMU proxy reaches ready after 28.39 s (total uptime ~52 s) with virtio-rng; prior 120 s failure traced to missing CRNG entropy; vendor 4.9.191 exact emulation not practical on QEMU virt |
| Clock/timer | Vendor `clock_getres` is invalid for dynamic clocks; `clock_gettime` is high resolution; private guard physically verified: guarded monotonic and asyncio resolution **1e-9 s** while raw `clock_getres` remained invalid |
| Extended stability | Clean two-hour run with original UI/backend and modern runtime; see [EXTENDED_STABILITY_REPORT.md](EXTENDED_STABILITY_REPORT.md) |
| Four printer-instance ports | Offline per-instance test of 7125/7126/7127/7128; see stability report |
| CORS | Narrow loopback proxy for `CXSW-OS-LANG`; allowed/disallowed origin tests passed |
| procd | Vendor scripts inspected; sample modern units syntax-checked; not installed |
| Lifecycle | Prototype self-test 16/16; actual bundle extraction/integration test status is recorded in the hardening report |
| Factory reset | `recovery.sh all` wipes UDISK/overlay; firmware-fit experiment and recovery strategy documented; recovery seed not installed |
| Physical test | **Phase 0C-5 PASS:** one 600-second isolated runtime test; CPython 3.12.16, simulated Klipper ready, Moonraker ready, 61/61 ready-period WS/listener checks, clock guard verified, no active update, stock PIDs/HTTP/config hashes unchanged, test root/staging removed, no G-code or physical printer access |
| Firmware deployment | Not started |

## 2. Selected runtime architecture

```text
/mnt/UDISK/sonicpad-runtime/
  releases/<version>/
  current -> releases/<version>
  previous -> releases/<version>
  config/
  data/
```

The vendor `/usr/share/klipper`, vendor Python 3.7 environments, Qt/QML shell, Django backend, drivers, kernel and `/etc/init.d` are preserved. The private runtime owns its Python and dependency tree and uses the device glibc 2.23 loader.

## 3. Deliverables

- [PHASE0C3_HARDENING_REPORT.md](PHASE0C3_HARDENING_REPORT.md)
- [CLOCK_COMPATIBILITY_REPORT.md](CLOCK_COMPATIBILITY_REPORT.md)
- [EXTENDED_STABILITY_REPORT.md](EXTENDED_STABILITY_REPORT.md)
- [RUNTIME_LIFECYCLE_DESIGN.md](RUNTIME_LIFECYCLE_DESIGN.md)
- [FACTORY_RESET_RECOVERY.md](FACTORY_RESET_RECOVERY.md)
- [PHYSICAL_TEST_PLAN.md](PHYSICAL_TEST_PLAN.md)
- [PHASE0C5_PHYSICAL_RUNTIME_REPORT.md](PHASE0C5_PHYSICAL_RUNTIME_REPORT.md)
- [PHASE0C4_PHYSICAL_RUNNER_REHEARSAL_REPORT.md](PHASE0C4_PHYSICAL_RUNNER_REHEARSAL_REPORT.md)
- Corrected physical-test tools: `tools/c3_physical_lib.sh`, `c3_physical_preflight.sh`, `c3_physical_run.sh`, `c3_physical_rollback.sh`, `c3_physical_monitor.py`, `c3_physical_update_check.sh`, `c3_phase0c4_rehearsal.py`, `c3_phase0c5_host_monitor.py`, `c3_phase0c5_remote_probe.py`
- Phase 0C-2 reports remain available in `docs/` and on the preservation branch.

## 4. Preservation

- **Sanitized public branch:** `phase0c3-hardening` in
  [`aminoac1d/sonicpad-ota`](https://github.com/aminoac1d/sonicpad-ota/tree/phase0c3-hardening).
  The branch preserves reports, build/probe scripts, test harnesses and selected
  sanitized evidence only; no firmware, proprietary binaries, raw device
  identifiers, credentials, private keys or private archive are committed.
- **Private encrypted archive:** maintained outside the public branch; the
  encrypted archive and its passphrase are kept separately. Verified SHA-256
  values and the passphrase file location are reported in the final delivery.
- The Phase 0C-4 corrections, Phase 0C-5 preflight-correction commit `03032064e66b2cf9009a8c2739bcd8f522ef1127`, rehearsal/regression evidence, physical runtime report and sanitized evidence are on the same preservation branch; the final report commit is the branch tip containing this file.

## 5. Resource and capability summary

- Device baseline (read-only, Phase 0C-2): 2,030,720 kB RAM, 1,476,208 kB `MemAvailable`, 0 swap; `/mnt/UDISK` 5.7 GiB free; `/overlay` 261.3 MiB free; `/rom` 415.5 MiB/100%.
- Phase 0C-2 runtime compressed bundle: about 71 MiB; apparent runtime tree about 226 MiB. Phase 0C-3 C3 bundle: **74 MiB compressed, 244,666,690 bytes (233.3 MiB) uncompressed, 9,962 members**, SHA-256 `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`.
- Two-hour Docker/emulation run: `sp-runtime` memory mean 164.13 MiB / max 211.1 MiB; `sp-ui` mean 243.0 / max 306.6 MiB; `sp-backend` mean 320.94 / max 463.8 MiB. Native-target resource use remains a physical-test verification item; these include qemu emulation overhead.
- Firmware-fit experiment: replacement rootfs squashfs **461,590,528 B (440.21 MiB)** against **512 MiB** partitions, ~71.8 MiB headroom.
- Read-only readiness (Phase 0C-4): MemAvailable **1,433,368 KiB**, UDISK free **5,940,556 KiB**, no memory PSI file (Linux 4.9), four stock Moonraker listeners HTTP 200; stock Klipper is already degraded (port 7125 state=error; 7126–7128 disconnected). Preflight thresholds 768 MiB RAM / 1 GiB UDISK and monitor abort thresholds 512 MiB are realistic.
- Physical runner rehearsal: actual bundle + device BusyBox in disposable arm64 containers; normal execution, existing-directory refusal, wrong hash, unsafe archive layout, port collision, failed startup, memory pressure, interruption, rollback after SIGKILL, duplicate execution and keep/rollback all passed.
- The first Phase 0C-5 attempt found no active update, only `/sbin/swupdate-progress -w`; the broad preflight false positive was corrected, regressed in 13 scenarios/108 checks, and accepted.
- **Physical Phase 0C-5 PASS:** ready span 599.97 s; Klipper max RSS 35,508 kB / 0.17% avg CPU; Moonraker 52,128 kB / 1.24%; internal monitor 22,664 kB / 6.15%; minimum MemAvailable 1,336,360 kB; minimum UDISK 5,602,744 kB; max 1-minute load 2.70; final test-tree growth 63 KiB. Stock Klipper remained in its accepted pre-existing error/disconnected state; stock config hashes matched before/after; UDISK recovered to 5,940,368 kB.
- **Observation:** the internal monitor's nominal 5-second sleep plus check work produced an average 7.65-second check cycle (79 checks over 596.8 s); all failure lists were empty.
- No physical device installation was performed; target firmware deployment and CAN hardware validation remain future gates.

## 6. Unresolved blockers / risks

1. **Physical CAN** compatibility (virtual CAN only tested; not part of the isolated runtime test).
2. **Procd/watchdog integration** and actual-bundle automatic rollback wiring.
3. **Firmware recovery seed** build/sign/flash/boot validation; only fit analysis and strategy exist.
4. **Phase 0C-1 physical USB gate** remains open.
5. **Internal monitor cadence observation:** nominal 5-second loop measured ~7.65 seconds per cycle; correct scheduling if strict 5-second cadence is required.
6. **Package metadata observation:** runtime `Git version`/`software_version`/`moonraker_version` report `?`; pinned source hashes verify Klipper v0.14.0 and Moonraker v0.11.0.
7. **Pre-existing stock Klipper degraded state** remains (one instance error, three disconnected; missing configured printer MCU serial endpoint); accepted for the isolated test and unchanged.
8. **Firmware deployment** not authorized in this phase.

## 7. Readiness

- **Offline/container hardening:** GO, with evidence.
- **Corrected physical runner:** GO; 13 scenarios / 108 checks passed offline.
- **Reversible isolated physical runtime test:** **GO — one approved 600-second validation completed successfully**; no physical printer/hardware access and stock state preserved.
- **Firmware deployment / factory-reset seed activation:** NO-GO for now; requires a later firmware phase and physical validation.

## 8. Next steps

1. Review the completed Phase 0C-5 physical runtime report and sanitized/private evidence.
2. Address the internal monitor cadence observation (~7.65 s measured vs 5 s nominal) if strict 5-second scheduling is required; do not rerun physical validation without new approval.
3. Decide whether to install/embed version metadata for Klipper/Moonraker packages (source pins are verified).
4. Validate procd supervision and a real reload/health watchdog for automatic rollback.
5. If factory-reset recovery is prioritized, build a recovery-seed helper and test it in a non-flashed sandbox and later firmware phase.
6. Keep Phase 0C-1 USB/flash gate closed until separate approval; no firmware or stock cutover is authorized.
