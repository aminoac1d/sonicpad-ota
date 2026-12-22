# Phase 3B — candidate service rehearsal

> Phase 3C supersedes the fixture- and lab-only limits below and documents the
  real RC1 integration in [PHASE3C_RC1.md](PHASE3C_RC1.md).

The [runner](../tools/phase3_services.py) starts four child processes from one trusted lab release. It uses a fresh temporary configuration, simulated MCU dictionary, debug output and a local stand-in for the Creality API. No stock ports, print jobs, USB mounts or service configuration are required. The CLI leaves release pointers unchanged.

## Reproduce

From the repository root on Linux with Python 3.12 run

```sh
python3 -m unittest discover -s revival/tools -p 'test_phase3*.py' -v
```

For the separate real-seed rehearsal, first follow [Phase 3A](PHASE3_INTEGRATION.md) on an isolated ARM64 lab system with compatible libraries and /proc access. Use a disposable trusted checkout. Run this from the same shell after staging.

```sh
python3 revival/tools/phase3_services.py "${lab:?missing staged lab}" rc1-lab
```

The smoke test checks the staged manifest, starts Klippy in debug mode and waits for its Unix socket. It starts Moonraker, the local builder and routing proxy on ephemeral loopback ports. A new data directory contains config, logs, comms and gcodes. The fixture checks the get_server_url rewrite and preservation of an unrelated method. The probe checks the builder separately via /health. It makes no build or export request.

Three consecutive samples must match. Linux socket inodes must tie each HTTP listener to its launched process. The builder must advertise the staged source commit and STM32F401 profile. Moonraker must report Klippy connected, ready and using the generated printer.cfg with display_status, pause_resume and virtual_sdcard present. The startup budget is 120 seconds with checks between probes. Service cleanup precedes the final manifest check.

## Results and limits

20 tests passed on x86_64 Linux with Python 3.12.16 in 7.486 seconds. These include the 14 Phase 3A tests and [six new cases](../tools/test_phase3_services.py).

| Case | Observed outcome |
|---|---|
| Four processes together | Three consecutive healthy samples, lab trial accepted |
| Unrelated TCP listener | Rejected before querying the unrelated service |
| Wrong printer config | Timed out and restored previous release |
| Missing printer objects | Timed out and restored previous release |
| Builder version mismatch | Timed out and restored previous release |
| Klippy child exits early | Detected exit code 4 and restored previous release |

The builder and proxy executed the repository Python code checked against Phase 2D pins. The test used the workstation interpreter, simulated Klippy and Moonraker processes and substitute archives. AF_UNIX creation returned EPERM here, so only the test used a file marker for socket readiness. The real-seed CLI always requires a socket. The fixture verifies HTTP routing behavior independently of nginx, the original screen and actual Django responses.

The real ARM64 C3 archive was unavailable for this run. Real-seed startup, clock behavior, warning-free Moonraker logs, actual MCU generation through the vendor screen, procd handover, boot recovery and USB installation remain open. No SWU was generated or installed.
