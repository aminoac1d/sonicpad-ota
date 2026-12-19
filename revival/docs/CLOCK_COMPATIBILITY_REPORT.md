# SonicPad Revival — Phase 0C-3 Clock Compatibility Report

**Date:** 2026-12-19  
**Scope:** The reported `CLOCK_MONOTONIC` resolution anomaly and timer reliability on the SonicPad Linux 4.9.191 / glibc 2.23 platform.  
**Related:** [PHASE0C2_RUNTIME_REPORT.md](PHASE0C2_RUNTIME_REPORT.md), [EXTENDED_STABILITY_REPORT.md](EXTENDED_STABILITY_REPORT.md), [RUNTIME_LIFECYCLE_DESIGN.md](RUNTIME_LIFECYCLE_DESIGN.md).

## 1. Summary

The earlier observation is reproduced and refined:

- **`clock_gettime` is usable.** `CLOCK_REALTIME`, `CLOCK_MONOTONIC` and `CLOCK_MONOTONIC_RAW` produce sane, advancing values on the device.
- **`clock_getres` is unreliable for dynamic clocks.** It returns success (`ret == 0`, `errno == 0`) but leaves invalid-looking values in the caller's `timespec`: `tv_sec = 0` with `tv_nsec` often far above 1e9, or Python-reported "resolutions" of 4.27e9 or 8.74e9 seconds. The values vary between runs.
- CPU clocks (`CLOCK_PROCESS_CPUTIME_ID`, `CLOCK_THREAD_CPUTIME_ID`) reported 1 ns correctly in the same process.
- Actual timing is high-resolution: a 100k-call spin had a 2.083 µs minimum timestamp delta; 1 ms sleeps measured 1.025890/1.064891/1.129142 ms (min/median/max); a 1 s sleep measured 1.001133166 s.
- The correct interpretation is **"broken/uninitialized `clock_getres` result for dynamic clocks"**, not "coarse 10 ms `CLOCK_MONOTONIC` timer."

A narrow runtime guard was developed because CPython's asyncio reads `time.get_clock_info('monotonic').resolution`. A simulation that injects the same invalid resolution caused asyncio to fire 0.2/0.5/1.0 s timers almost immediately; with the guard, the same test measured 0.2103/0.5075/1.0074 s. The guard is inert when the reported resolution is sane.

## 2. Device evidence

Read-only device probes (no files were written on the device; Python invoked with `-B -S`):

- [device-clock-probe.txt](../artifacts/phase0c2/device-clock-probe.txt)
- [device-clock-ctypes.txt](../artifacts/phase0c2/device-clock-ctypes.txt)
- [device-clock-repeat.txt](../artifacts/phase0c2/device-clock-repeat.txt)
- [kernel-config-4.9.191.txt](../artifacts/phase0c2/kernel-config-4.9.191.txt)

| Probe | Observation |
|---|---|
| `time.get_clock_info('monotonic')` | `resolution=1e-09` reported consistently on vendor Python 3.7 (200/200 calls in the repeat run) |
| `time.clock_getres(CLOCK_MONOTONIC)` | 637855325.4174477 s, 8744863373.696024 s, or 4272388895.7705784 s in different runs |
| direct libc `clock_getres` for REALTIME, MONOTONIC, MONOTONIC_RAW | return 0, `tv_sec=0`, `tv_nsec` > 1e9 (e.g. 637855325417447660) |
| direct libc `clock_gettime` | sane realtime 1797669769.778338287; monotonic 43774.140998208; raw 43773.692464164 |
| CPU clock `clock_getres` | 1 ns |
| `time.monotonic_ns()` samples | advancing by ~2.5–2.8 µs in the repeated sample |
| 100 × `sleep(0.001)` | min 1.025890 ms, median 1.064891 ms, max 1.129142 ms |
| 1 s `sleep` | 1.001133166 s |
| 100k-call spin | minimum delta 2.083 µs; unique timestamp count 100,000 over 233.717 ms |
| kernel timing support | `HIGH_RES_TIMERS=y`, `NO_HZ_IDLE`, `HZ=250`, clocksource `arch_sys_counter` |

The invalid values come from the device's kernel/glibc dynamic-clock `clock_getres` path; exact root cause was not changed or patched, because this phase deliberately leaves the kernel and original system Python untouched. The Debian 4.9.228 full-system test (same userspace, different 4.9 kernel) reported `resolution=1e-09` from Python 3.12, so the defect is vendor-4.9.191-specific or an environment interaction, not a generic Linux 4.9 series behavior.

## 3. Why it matters (and why it usually does not)

| Consumer | Clock API | Effect of bad `clock_getres` |
|---|---|---|
| Klipper reactor and most Klipper code | `time.monotonic()` -> `clock_gettime` | None directly |
| Klipper `c_helper.so` `get_monotonic()` | `clock_gettime(CLOCK_MONOTONIC_RAW)` | None directly; loaded and worked |
| Moonraker/Tornado event loop | `time.monotonic()` -> `clock_gettime` | None directly |
| `asyncio.BaseEventLoop` | calls `time.get_clock_info('monotonic').resolution` in `__init__` and adds it to its scheduling horizon | If a future CPython build receives the invalid value, timers can fire up to that value early |
| Python `time.sleep` / `time.perf_counter` | `clock_gettime`/`nanosleep` | Actual timing works as measured |
| Python `time.get_clock_info` / `time.clock_getres` | `clock_getres` | Returns the unreliable values |

CPython's C implementation of `time.get_clock_info('monotonic')` calls `clock_getres` and does not sanitize the result. Vendor Python 3.7 happened to report 1 ns consistently in 200 calls, but this is not guaranteed for a CPython 3.12 binary calling the same broken kernel interface. The 3.12 guard is therefore a defensive necessity, not a claim that every Python build will necessarily fail.

## 4. Narrow runtime compatibility guard

The guard is a private `sitecustomize.py` under [artifacts/phase0c3/clock/guard](../artifacts/phase0c3/clock/guard) and is included in the Phase 0C-3 runtime image's private `site/guard` directory. It:

- wraps only `time.get_clock_info`;
- affects only `monotonic` and `perf_counter`;
- leaves valid results untouched;
- substitutes `1e-9` only if the result is non-numeric, non-finite, non-positive, or greater than 1 ms;
- never touches `/usr/lib/python3.7`, system Python, glibc, or the kernel.

Selected source:

```python
if name in ("monotonic", "perf_counter"):
    res = info.resolution
    if (not isinstance(res, (int, float)) or
            not math.isfinite(res) or res <= 0.0 or res > 1e-3):
        info.resolution = 1e-9
```

The threshold (1 ms) is deliberately conservative for a Linux high-resolution clock; normal Linux monotonic resolution is far below 1 ms. The guard is active only in the private runtime process.

## 5. Clock simulation and asyncio scheduling tests

To test the guard without modifying the device, a private aarch64 shared library was built for glibc 2.17 that intercepts `clock_getres` and returns `tv_sec=1, tv_nsec=0` (resolution 1.0 s) for REALTIME/MONOTONIC/MONOTONIC_RAW, while leaving CPU clocks alone. This is a deterministic stand-in for the vendor defect; it is not a kernel patch.

Evidence: [clockres_bug.c](../artifacts/phase0c3/clock/clockres_bug.c), [clockres_bug-build.log](../artifacts/phase0c3/clock/clockres_bug-build.log), [asyncio-clock-test-clean.log](../artifacts/phase0c3/clock/asyncio-clock-test-clean.log), and [c3_asyncio_clock_test.py](../tools/c3_asyncio_clock_test.py).

Test program: schedule three asyncio sleeps of 0.2, 0.5 and 1.0 s and print actual elapsed times. Run with the device glibc under qemu-user, using a guest-only LD_PRELOAD.

| Case | `loop._clock_resolution` | Timer elapsed times (0.2 / 0.5 / 1.0 s) | Result |
|---|---:|---|---|
| baseline, no shim | 1e-09 | 0.2114 / 0.5077 / 1.0075 s | correct |
| simulated clock defect, no guard | 1.0 | 0.2108 / 0.2120 / 0.2125 s | **all three timers fired immediately after 0.2 s** |
| simulated clock defect + guard | 1e-09 | 0.2103 / 0.5075 / 1.0074 s | correct |
| guard only (normal clock) | 1e-09 | 0.2109 / 0.5073 / 1.0088 s | correct, no regression |

The guard is therefore tested as necessary under a realistic invalid-resolution condition and inert under the valid clock. The actual vendor Python 3.12 behavior on hardware remains a physical-test verification item.

## 6. WebSocket heartbeat, reconnect, timeouts and simulated printing

The stability harness [tests/portable-shell/c3_extended_stability.py](../tests/portable-shell/c3_extended_stability.py) exercises the event loop and API, not just the clock helper:

- WebSocket heartbeat: sends WebSocket Ping frames; waits for Pong; a missing Pong within 8 s is recorded.
- Reconnect: force-closes and reconnects every 300 s in the two-hour run; also reconnects on errors.
- Timeouts: deliberately uses a very short HTTP client timeout and then verifies normal requests continue.
- Simulated printing: periodic `M104`, `M140`, `M106`, `M107`, `G4` and `M114` commands through Moonraker to Klipper's host-simulator dictionary; no physical heater/MCU.
- Recovery: at 1800 s sends Klipper `RESTART` and verifies Moonraker/Klipper recovery.

A 75-second scaled smoke run passed with:
- 4 WebSocket connections and 3 forced reconnects; 79 requests / 75 responses; 81 notifications; 11 pings / 11 pongs; 0 WebSocket errors; 0 ping timeouts;
- 88 HTTP requests, 0 HTTP errors; 6 G-code commands, 0 G-code errors; 3 expected timeout exercises;
- Klipper RESTART generated `notify_klippy_disconnected` and `notify_klippy_ready`; recovery check succeeded;
- WS RTT p50 4.829 ms, p95 47.686 ms (local Docker/qemu-user environment).

A combined test then ran the real runtime under the **clock shim + guard**
(qemu-user with device glibc 2.23) and repeated the WebSocket/heartbeat/reconnect/
timeout/simulated-printing harness:

- guarded resolution and `loop._clock_resolution`: both **1e-09** under the 1 s
  shim, proving the guard is active and effective in the runtime process;
- 75-second smoke: 4 WebSocket connections / 3 forced reconnects, 79 requests /
  75 responses, 82 notifications, 11 pings / 11 pongs, 0 WebSocket errors,
  0 ping timeouts, 88 HTTP requests / 0 HTTP errors, 6 G-code commands / 0 G-code
  errors, 3 expected timeout exercises, 1 Klipper RESTART recovered;
- WS RTT p50 4.816 ms / p95 49.071 ms; HTTP RTT p50 13.843 ms / p95 171.416 ms.

Evidence: [guard-runtime-test.log](../artifacts/phase0c3/clock/guard-runtime-test.log),
[guard-runtime-summary.json](../artifacts/phase0c3/clock/guard-runtime-summary.json),
[guard-runtime-resolution.txt](../artifacts/phase0c3/clock/guard-runtime-resolution.txt).
This is the integration proof that the guard does not break the event loop and
that heartbeat/reconnect/timeout/printing traffic remains correct when the
invalid-resolution condition is simulated. The two-hour run used the normal
host clock and is reported separately.

The two-hour run is reported in [EXTENDED_STABILITY_REPORT.md](EXTENDED_STABILITY_REPORT.md). It uses the same harness with `C3_PING_SECONDS=15`, `C3_RECONNECT_SECONDS=300`, `C3_TIMEOUT_SECONDS=600`, and `C3_RESTART_SECONDS=1800`.

## 7. Timer accuracy conclusion and conditions

- The clock's **actual timekeeping** is high-resolution and adequate for Klipper/Moonraker host scheduling at the tested idle/simulated load.
- The vendor kernel's **`clock_getres`** is unusable for dynamic clocks; code must not rely on it for precision.
- The private guard is narrowly scoped and has been shown to restore correct asyncio timer behavior when the invalid value is present.
- Physical 4.9.191 validation should confirm the guard triggers (or is inert) with CPython 3.12.16 and should record `loop._clock_resolution` from the actual runtime. If the vendor kernel gives a sane value to Python 3.12, the guard will be inert.
- No claim is made about real-time scheduling under full printer load until the physical test; no console/kernel/glibc change is proposed.
- The kernel and original system Python were not modified.

## 8. Evidence

- [device-clock-probe.txt](../artifacts/phase0c2/device-clock-probe.txt)
- [device-clock-ctypes.txt](../artifacts/phase0c2/device-clock-ctypes.txt)
- [device-clock-repeat.txt](../artifacts/phase0c2/device-clock-repeat.txt)
- [asyncio-clock-test-clean.log](../artifacts/phase0c3/clock/asyncio-clock-test-clean.log)
- [guard/sitecustomize.py](../artifacts/phase0c3/clock/guard/sitecustomize.py)
- [c3_asyncio_clock_test.py](../tools/c3_asyncio_clock_test.py)
- [c3_extended_stability.py](../tests/portable-shell/c3_extended_stability.py)
- [EXTENDED_STABILITY_REPORT.md](EXTENDED_STABILITY_REPORT.md)
