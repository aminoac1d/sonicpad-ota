# SonicPad Revival — Phase 0C-3 Extended Stability Report

**Date:** 2026-12-19  
**Status:** Two-hour offline integration run completed (see results below).  
**Related:** [PHASE0C2_RUNTIME_REPORT.md](PHASE0C2_RUNTIME_REPORT.md), [CLOCK_COMPATIBILITY_REPORT.md](CLOCK_COMPATIBILITY_REPORT.md), [PHASE0C3_HARDENING_REPORT.md](PHASE0C3_HARDENING_REPORT.md).

## 1. Environment

| Component | Details |
|---|---|
| Host | Windows/WSL2 workstation; Docker Desktop with linux/arm64 emulation for the runtime and vendor backend, linux/amd64 for the original QML frontend |
| Runtime | `sp-runtime` container from image `sp-runtime:c3`; private CPython 3.12.16, Klipper v0.14.0, Moonraker v0.11.0, private `python-can`, private clock guard, full host-simulator dictionary configuration |
| Frontend | `sp-ui` container; original Creality QML shell + preserved `fluidd-pad-new` web UI, using the QML-stub build from Phase 0B and the erased EGL/Vulkan path |
| Vendor backend | `sp-backend` container; original vendor Django application, simulated UDISK |
| Simulated printer | Klipper host-simulator dictionary (`linuxprocess`); no physical MCU/heater/sensor/motor/serial/CAN/GPIO |
| Network | private Docker network `sp-net`; runtime 7125; UI proxies `127.0.0.1:7125`; no LAN exposure of the test API |
| Test output | `artifacts/phase0c3/out/run2h/` and `run2h-resource-monitor.csv` |
| Start / end (Europe/Berlin) | 2026-12-19 17:33:14 / ~19:33 (UTC 16:33:14 / ~18:33) |

The host startup of the vendor Django backend under qemu-user took **about 440 s** on this workstation (UI entrypoint log: `backend machine_info=200 after 220x2s`). This is a test-environment startup cost, not a runtime failure; the two-hour measurement began after UI/backend/runtime were ready.

## 2. Harness

[tests/portable-shell/c3_extended_stability.py](../tests/portable-shell/c3_extended_stability.py), stdlib-only, run with:

```sh
python3 -u /tests/c3_extended_stability.py 7200 /out/run2h
```

Defaults used for the two-hour run:

| Setting | Value |
|---|---:|
| Ping interval | 15 s |
| Forced WebSocket reconnect | 300 s |
| HTTP timeout-injection test first at | 600 s, then every 3600 s |
| Klipper `RESTART` first at | 1800 s, then every 7200 s |
| Progress sample | 60 s |
| Requested duration | 7200 s |

The harness:

- opens a WebSocket, subscribes to `printer.objects.subscribe` for `print_stats`, `toolhead`, `extruder`, `heater_bed`, `virtual_sdcard` (when present), and `webhooks`;
- sends WebSocket Ping frames and counts Pong frames, with an 8 s ping-timeout threshold;
- forces a reconnect periodically and reconnects on errors;
- continuously calls `/server/info`, `/printer/info`, `/printer/objects/list`, `/server/gcode_store`, `/access/oneshot_token`, `/printer/objects/query` and `/printer/gcode/script`;
- drives a simulated workload of `M104`, `M140`, `G4`, `M106`, `M107`, `M114` commands (no physical heater/MCU);
- injects a deliberately tiny HTTP timeout as a timeout-handling test, then continues normal calls;
- at 1800 s sends Klipper `RESTART` and waits for Moonraker/Klipper recovery;
- records every outstanding error and recovery event with a timestamp.

The original UI and backend were left running for the entire test; the UI was also queried through CDP at the start/midpoint/end. A first attempt was aborted after ~24 minutes because its workload contained `G1 X10 Y10`/`G1 X20 Y20` while the simulated printer intentionally had no homing; those commands returned 400 `Must home axis first`. That attempt is preserved under `out/run2h-aborted-g1/`. The clean run below removed only those physical-axis moves and used G-code accepted by the host simulator.

## 3. Results (clean two-hour run)

**Final summary:** [c3-extended-summary.json](../artifacts/phase0c3/out/run2h/c3-extended-summary.json)  
**Progress series:** [c3-extended-progress.log](../artifacts/phase0c3/out/run2h/c3-extended-progress.log)  
**Resource series:** [run2h-resource-monitor.csv](../artifacts/phase0c3/out/run2h-resource-monitor.csv)

| Measurement | Result |
|---|---|
| Requested / actual wall time | 7200 s / **7201.167 s** |
| Summary reason / rc | `completed` / `0` |
| WebSocket connections | 24 |
| Forced reconnects | 23 |
| WebSocket errors | 0 |
| WebSocket requests / responses | 7224 / 7200 |
| WebSocket notifications | 7575 |
| Ping frames / Pong frames | 456 / 456 |
| Ping timeouts | 0 |
| Subscription errors | **1** (at the deliberate Klipper restart) |
| HTTP requests / HTTP errors | 8359 / **2** (both during the deliberate Klipper restart) |
| G-code commands / G-code errors | 477 / **0** |
| Deliberate timeout tests / expected timeouts | 2 / 2 |
| Klipper RESTARTs sent / recovered | 1 / 1 |
| Error count / event count | 3 / 1 |
| WebSocket RTT (ms) | min 3.423, p50 **4.846**, p95 28.479, max 3571.301 |
| HTTP RTT (ms) | min 9.086, p50 **14.319**, p95 164.03, max 4123.873 |
| Final WebSocket state | connected, last error none |

The **three errors** are all coincident with the controlled Klipper `RESTART` at 1800 s:

| t (s) | Event |
|---:|---|
| 1800.52 | WebSocket subscription got HTTP/JSON 503 `Klippy Host not connected` |
| 1801.29 | `/printer/info` returned 503 `Klippy Host not connected` |
| 1801.71 | `/printer/objects/query?...` returned 503 `Klippy Host not connected` |

Recovery completed with one `notify_klippy_disconnected` and one `notify_klippy_ready`
notification; the harness recorded `klipper_restart_recovered` at t=1805.33 s.
There were **no G-code errors** and no WebSocket errors during the run. The
maximum RTT samples are dominated by the deliberate timeout/restart windows;
the p50 and p95 values above describe normal operation.

## 4. Resource usage

`docker stats --no-stream` was sampled every 30 s; the cleaned series has 225
samples per container (675 rows). CPU percentages are Docker cgroup percentages
and can exceed 100% when qemu-user uses multiple host cores. Memory values are
container working-set figures, including qemu emulation overhead, not native
SonicPad use.

| Container | Samples | CPU mean / median / p95 / max | Memory MiB mean / median / min / max |
|---|---:|---|---|
| `sp-runtime` | 225 | 8.75% / 7.89% / 17.72% / 24.97% | 164.13 / 151.0 / 127.5 / 211.1 |
| `sp-ui` | 225 | 20.41% / 20.48% / 27.41% / 32.29% | 243.0 / 236.2 / 150.2 / 306.6 |
| `sp-backend` | 225 | 49.26% / 48.21% / 102.69% / 136.75% | 320.94 / 310.8 / 204.7 / 463.8 |

Evidence: [run2h-resource-monitor-clean.csv](../artifacts/phase0c3/out/run2h-resource-monitor-clean.csv), [run2h-resource-stats.json](../artifacts/phase0c3/out/run2h-resource-stats.json). The vendor backend and QML frontend add substantial emulation CPU in this workstation test; these are not claims about target power/CPU consumption. No memory exhaustion or swap pressure was observed.

## 5. Original frontend/backend

All three containers were reported `Up 2 hours` at the end of the run. The
original QML/web shell (`fluidd-pad-new`) and the vendor Django backend remained
running throughout. Mid-run samples showed the legacy `Must home axis first`
error banner left from the aborted G1 attempt; this was not produced by the
clean workload. After the run, the frontend was reloaded through the final
narrowed CORS proxy and showed:

```text
url:   http://127.0.0.1:8000/#/Home
title: fluidd-pad-new
text:  0/210 ℃  0/65 ℃  ...  Nozzle 0 ℃ 210 ℃  Hot bed 0 ℃ 65 ℃
```

The error banner was gone after the reload. Evidence:
[ui-final-state.txt](../artifacts/phase0c3/out/ui-final-state.txt), [c3-ui-final-home.png](../artifacts/phase0c3/out/c3-ui-final-home.png), [cors-proxy-final-actual-test.log](../artifacts/phase0c3/cors-proxy-final-actual-test.log).
The backend logged normal `200` responses for `/settings/machine_info/`; the
known BusyBox `wifid: not found` warnings are non-fatal vendor environment gaps.

## 6. Four printer-instance port mappings

All four generated per-instance pairs were started under qemu-user with the
device glibc and the private guard/python-can overlay:

| Instance | Moonraker port | Klippy UDS | HTTP /printer/info | WebSocket printer.info | Config evidence |
|---|---:|---|---|---|---|
| 1 | 7125 | `/tmp/klippy_uds` | 200, state ready | ready | `/root/c2/four-instance/i1/printer.cfg` |
| 2 | 7126 | `/tmp/klippy_uds2` | 200, state ready | ready | `/root/c2/four-instance/i2/printer.cfg` |
| 3 | 7127 | `/tmp/klippy_uds3` | 200, state ready | ready | `/root/c2/four-instance/i3/printer.cfg` |
| 4 | 7128 | `/tmp/klippy_uds4` | 200, state ready | ready | `/root/c2/four-instance/i4/printer.cfg` |

Each port reported a distinct Klipper configuration path and each WebSocket
`printer.info` response matched its instance. This validates the four vendor
port/socket mappings offline using generated per-instance configs; the stock
vendor init scripts and services were not modified. Evidence:
[four-port-instance-probe.log](../artifacts/phase0c3/four-port-instance-probe.log).

## 6.1 Full-system Linux 4.9.228 soak (600 s)

To extend the Linux 4.9 observation window beyond the startup/120 s question,
the same extended harness was run **inside** the full-system Debian arm64 Linux
4.9.228 QEMU VM (device glibc 2.23, private CPython 3.12.16, Klipper/Moonraker,
virtio-rng, full host-simulator config). Evidence:
[qemu49-full-c3-soak.log](../artifacts/phase0c3/qemu49-full-c3-soak.log).

- Startup: entropy_avail 1405; Klipper start at 14.01 s uptime; socket at 21.27 s;
  Moonraker HTTP became reachable at **48.73 s** uptime (26.306 s after its
  start). Klippy was initially disconnected at the first HTTP response and
  connected during the readiness probes; the harness waited for healthy state.
- Soak: **600.851 s completed**, 0 WebSocket errors, 0 ping timeouts, 0 G-code
  errors; 10 WebSocket connections and 9 forced reconnects; 110 pings/pongs;
  690 HTTP requests; 41 G-code commands; 3 expected timeout exercises; 1 Klipper
  RESTART sent and recovered. The 2 recorded errors were both transient 503s
  during that deliberate RESTART (`Klippy Host not connected`), matching the
  controlled-restart pattern in the two-hour run.
- WebSocket RTT p50 12.676 ms / p95 53.993 ms; HTTP RTT p50 33.748 ms / p95
  241.306 ms (emulated 2-core QEMU).
- Known non-fatal Moonraker `ip -json -det address` network-stat warnings
  continued in the guest; they did not affect readiness or traffic.
- The guest powered off cleanly at 685.46 s uptime after diagnostics.

This is a 4.9 **proxy kernel** (Debian 4.9.228), not the vendor 4.9.191 kernel;
it demonstrates a 10-minute 4.9 userspace/event-loop observation window well
beyond the prior 120 s failure, while cross-architecture QEMU timing remains
slower than target hardware. Physical 4.9.191 validation is still required.


## 7. Interpretation and limitations

- This is an **offline emulation/container test**, not a target-kernel or target-hardware test. The runtime uses CPython 3.12.16 with the device glibc 2.23 under qemu-user; the vendor backend and original QML shell also run under emulation. The measurement demonstrates application-level stability under sustained traffic and controlled reconnect/restart, not physical MCU timing.
- The known vendor `clock_getres` defect is not present under the WSL host kernel; the private guard is validated separately by the clock shim test ([CLOCK_COMPATIBILITY_REPORT.md](CLOCK_COMPATIBILITY_REPORT.md)). A physical 4.9.191 run is required for the final clock/timer validation.
- The pristine vendor Moonraker uses port 7125 and per-instance UDS paths. All four port mappings are tested offline in Section 6 using generated per-instance configs; vendor stock scripts were not modified.
- Error counts should be read with the event list: transient HTTP/WS errors that occur while Klipper is deliberately restarted are expected and are reported separately from steady-state errors. The harness records them permanently so the record is exact rather than filtered.
- The original UI displayed a stale `Must home axis first` error banner from the aborted G1 attempt during part of the clean run; it was not generated by the clean workload (which has zero G-code errors). The final UI state is recorded separately.
- No claim is made for physical CAN, physical printer endpoints, firmware deployment, factory reset, or vendor startup scripts. Those remain future phases.
