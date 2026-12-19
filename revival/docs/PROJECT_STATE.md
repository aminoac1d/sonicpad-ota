# SonicPad Revival — Project State (Phase 0C-5 attempt)

**Date:** 2026-12-20  
**Architecture:** Candidate A selected — original Creality OS/kernel/UI/hardware services + independent modern CPython runtime.  
**Alternatives:** Debian, Alpine and Buildroot frozen as fallbacks; not developed further without a confirmed blocker.  
**Phase verdict:** The single approved Phase 0C-5 physical attempt was **blocked at the reviewed read-only preflight** by a vendor `/sbin/swupdate-progress -w` watcher false positive. The isolated runtime was **not executed**; staging was removed and stock state was unchanged. Firmware deployment not started.

## 1. Current technical state

| Area | State |
|---|---|
| Original OS/kernel | Linux 4.9.191 aarch64; no kernel, glibc, system Python or vendor service modification |
| Modern runtime | CPython 3.12.16, Klipper v0.14.0, Moonraker v0.11.0, private python-can overlay and clock guard |
| `python-can==3.3.4` | Resolved from official sdist (SHA-256 `2d3c223b7adc4dd46ce258d4a33b7e0dbb6c339e002faa40ee4a69d5fdce9449`), pure-Python wheel built; virtual CAN and Klipper CAN import tested; physical CAN untested |
| Moonraker Linux 4.9 | Full-system Debian 4.9.228 QEMU proxy reaches ready after 28.39 s (total uptime ~52 s) with virtio-rng; prior 120 s failure traced to missing CRNG entropy; vendor 4.9.191 exact emulation not practical on QEMU virt |
| Clock/timer | Vendor `clock_getres` is invalid for dynamic clocks; `clock_gettime` is high resolution; private guard developed and simulated; physical validation pending |
| Extended stability | Clean two-hour run with original UI/backend and modern runtime; see [EXTENDED_STABILITY_REPORT.md](EXTENDED_STABILITY_REPORT.md) |
| Four printer-instance ports | Offline per-instance test of 7125/7126/7127/7128; see stability report |
| CORS | Narrow loopback proxy for `CXSW-OS-LANG`; allowed/disallowed origin tests passed |
| procd | Vendor scripts inspected; sample modern units syntax-checked; not installed |
| Lifecycle | Prototype self-test 16/16; actual bundle extraction/integration test status is recorded in the hardening report |
| Factory reset | `recovery.sh all` wipes UDISK/overlay; firmware-fit experiment and recovery strategy documented; recovery seed not installed |
| Physical test | Phase 0C-5 attempt: exact reviewed C4 scripts/pinned bundle staged and hash-verified; reviewed preflight refused because of persistent vendor `/sbin/swupdate-progress -w`; no test root/runner/listener; staging removed; stock unchanged; **no physical runtime executed** |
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
- Corrected physical-test tools: `tools/c3_physical_lib.sh`, `c3_physical_preflight.sh`, `c3_physical_run.sh`, `c3_physical_rollback.sh`, `c3_physical_monitor.py`, and `c3_phase0c4_rehearsal.py`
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
- The Phase 0C-4 corrections, rehearsal evidence and updated physical plan are added to the same preservation branch; the final corrected commit is reported in the Phase 0C-4 delivery.

## 5. Resource and capability summary

- Device baseline (read-only, Phase 0C-2): 2,030,720 kB RAM, 1,476,208 kB `MemAvailable`, 0 swap; `/mnt/UDISK` 5.7 GiB free; `/overlay` 261.3 MiB free; `/rom` 415.5 MiB/100%.
- Phase 0C-2 runtime compressed bundle: about 71 MiB; apparent runtime tree about 226 MiB. Phase 0C-3 C3 bundle: **74 MiB compressed, 244,666,690 bytes (233.3 MiB) uncompressed, 9,962 members**, SHA-256 `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`.
- Two-hour Docker/emulation run: `sp-runtime` memory mean 164.13 MiB / max 211.1 MiB; `sp-ui` mean 243.0 / max 306.6 MiB; `sp-backend` mean 320.94 / max 463.8 MiB. Native-target resource use remains a physical-test verification item; these include qemu emulation overhead.
- Firmware-fit experiment: replacement rootfs squashfs **461,590,528 B (440.21 MiB)** against **512 MiB** partitions, ~71.8 MiB headroom.
- Read-only readiness (Phase 0C-4): MemAvailable **1,433,368 KiB**, UDISK free **5,940,556 KiB**, no memory PSI file (Linux 4.9), four stock Moonraker listeners HTTP 200; stock Klipper is already degraded (port 7125 state=error; 7126–7128 disconnected). Preflight thresholds 768 MiB RAM / 1 GiB UDISK and monitor abort thresholds 512 MiB are realistic.
- Physical runner rehearsal: actual bundle + device BusyBox in disposable arm64 containers; normal execution, existing-directory refusal, wrong hash, unsafe archive layout, port collision, failed startup, memory pressure, interruption, rollback after SIGKILL, duplicate execution and keep/rollback all passed.
- The Phase 0C-5 attempt found no active `swupdate` update, only the boot-time `/sbin/swupdate-progress -w` watcher. Reviewed preflight rejected the watcher due to its broad `swupdate` substring check; no bypass or script edit was attempted.
- Read-only readiness (Phase 0C-5 attempt): MemAvailable **1,424,264 KiB**, UDISK free **5,940,440 KiB**, stock Klipper already degraded (`printer.cfg` points to missing `/dev/serial/by-id/usb_serial_1`; logged "Unable to connect"). Staging removed; UDISK recovered to 5,940,464 KiB; stock PIDs/HTTP states unchanged.
- No test runtime RSS/CPU, clock-guard, CPython/Klipper/Moonraker device execution, HTTP/WebSocket or listener-isolation results: the runtime was not started.
- No physical device installation was performed, so target-hardware resource use remains a physical-test verification item.

## 6. Unresolved blockers / risks

1. **Physical 4.9.191 validation** of the modern runtime and clock guard.
2. **Physical CAN** compatibility (virtual CAN only tested).
3. **Procd/watchdog integration** and actual-bundle automatic rollback wiring.
4. **Firmware recovery seed** build/sign/flash/boot validation; only fit analysis and strategy exist.
5. **Phase 0C-1 physical USB gate** remains open.
6. **Physical test** is corrected and rehearsed offline, not executed. Phase 0C-5 was blocked by the reviewed preflight's `swupdate` substring check matching the persistent vendor `/sbin/swupdate-progress -w`; a corrected preflight, fresh review and new explicit physical approval are required.
7. **Pre-existing stock Klipper degraded state** (one instance error, three disconnected before any Phase 0C-5 work; missing configured printer MCU serial endpoint): reviewer accepted it for the isolated test, but the test did not start for the separate preflight reason.
8. **Firmware deployment** not authorized in this phase.

## 7. Readiness

- **Offline/container hardening:** GO, with evidence.
- **Corrected physical runner:** GO for review; offline rehearsal evidence is complete.
- **Reversible physical runtime test:** BLOCKED at reviewed preflight in Phase 0C-5; no runtime executed. Correct the vendor-watcher false positive, re-review/rehearse, and obtain new approval.
- **Firmware deployment / factory-reset seed activation:** NO-GO for now; requires a later firmware phase and physical validation.

## 8. Next steps

1. Review the Phase 0C-5 preflight-failure report and sanitized evidence.
2. Correct the preflight firmware-update check to distinguish active `swupdate`/update activity from the persistent vendor `/sbin/swupdate-progress -w` watcher; rehearse the false-positive scenario offline.
3. Independently review that correction and obtain new explicit approval for a physical window using the fixed bundle SHA-256 and corrected scripts.
4. Pending a successful test: record physical Linux 4.9.191 clock behavior and `loop._clock_resolution`; verify guard triggers/inertness.
5. Validate procd supervision and a real reload/health watchdog for automatic rollback.
6. If factory-reset recovery is prioritized, build a recovery-seed helper and test it in a non-flashed sandbox and later firmware phase.
7. Keep Phase 0C-1 USB/flash gate closed until separate approval.
