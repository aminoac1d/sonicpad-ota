# SonicPad Revival — Project State (Phase 0C-3)

**Date:** 2026-12-19  
**Architecture:** Candidate A selected — original Creality OS/kernel/UI/hardware services + independent modern CPython runtime.  
**Alternatives:** Debian, Alpine and Buildroot frozen as fallbacks; not developed further without a confirmed blocker.  
**Phase verdict:** Offline hardening complete; reversible physical runtime test prepared but **not executed**; firmware deployment not started.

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
| Physical test | Prepared scripts and plan; syntax-checked only; not copied to or run on device |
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
- This file: `PROJECT_STATE.md`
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
- The current branch commit is reported in the final delivery; the default
  branch was not modified.

## 5. Resource and capability summary

- Device baseline (read-only, Phase 0C-2): 2,030,720 kB RAM, 1,476,208 kB `MemAvailable`, 0 swap; `/mnt/UDISK` 5.7 GiB free; `/overlay` 261.3 MiB free; `/rom` 415.5 MiB/100%.
- Phase 0C-2 runtime compressed bundle: about 71 MiB; apparent runtime tree about 226 MiB. Phase 0C-3 C3 bundle: **74 MiB compressed, 244,666,690 bytes (233.3 MiB) uncompressed, 9,962 members**, SHA-256 `b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11`.
- Two-hour Docker/emulation run: `sp-runtime` memory mean 164.13 MiB / max 211.1 MiB; `sp-ui` mean 243.0 / max 306.6 MiB; `sp-backend` mean 320.94 / max 463.8 MiB. Native-target resource use remains a physical-test verification item; these include qemu emulation overhead.
- Firmware-fit experiment: replacement rootfs squashfs **461,590,528 B (440.21 MiB)** against **512 MiB** partitions, ~71.8 MiB headroom.
- No physical device installation was performed, so target-hardware resource use remains a physical-test verification item.

## 6. Unresolved blockers / risks

1. **Physical 4.9.191 validation** of the modern runtime and clock guard.
2. **Physical CAN** compatibility (virtual CAN only tested).
3. **Procd/watchdog integration** and actual-bundle automatic rollback wiring.
4. **Firmware recovery seed** build/sign/flash/boot validation; only fit analysis and strategy exist.
5. **Phase 0C-1 physical USB gate** remains open.
6. **Physical test** is prepared, not executed; approval and bundle hash required.
7. **Firmware deployment** not authorized in this phase.

## 7. Readiness

- **Offline/container hardening:** GO, with evidence.
- **Reversible physical runtime test:** CONDITIONAL GO after review/approval; no hardware writes have been executed.
- **Firmware deployment / factory-reset seed activation:** NO-GO for now; requires a later firmware phase and physical validation.

## 8. Next steps

1. Review the deliverables and preservation branch/private archive.
2. Approve a reversible physical-test window using [PHYSICAL_TEST_PLAN.md](PHYSICAL_TEST_PLAN.md), with exact runtime bundle SHA-256.
3. Record physical Linux 4.9.191 clock behavior and `loop._clock_resolution`; verify guard triggers/inertness.
4. Validate procd supervision and a real reload/health watchdog for automatic rollback.
5. If factory-reset recovery is prioritized, build a recovery-seed helper and test it in a non-flashed sandbox and later firmware phase.
6. Keep Phase 0C-1 USB/flash gate closed until separate approval.
