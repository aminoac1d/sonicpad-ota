# SonicPad Revival — Phase 0C-2: Modern Printing Runtime Feasibility

**Date:** 2026-12-19  
**Scope:** Determine whether the original SonicPad OS/kernel can host an independently maintainable modern printing runtime. No physical device writes, package installations, restarts, flashes or printer commands were performed. Phase 0C-1 remains **CONDITIONAL GO**; physical USB installation is still an unresolved release gate.

**Result in one line:** **Candidate A (self-contained modern CPython + private Python dependencies) is GO and selected.** A real Klipper v0.14.0 + Moonraker v0.11.0 runtime was built offline, started under the extracted 54.20 rootfs/glibc 2.23, and driven by the original Creality QML frontend and vendor Django backend. Production rollout is still **conditional** on physical Linux 4.9.191 validation, the clock-resolution risk below, and the pending hardware tests.

---

## 1. Verdicts

| Candidate | Technical verdict | Selection | Reason |
|---|---|---|---|
| **A — self-contained modern CPython + private packages** | **GO** | **Selected** | Working offline prototype with Python 3.12.16, Klipper v0.14.0, Moonraker v0.11.0 and the original frontend. Smallest demonstrated runtime that leaves original `/usr`, vendor Python/Qt/Django/drivers and system libraries untouched. |
| **B — Buildroot minimal ARM64 userspace** | **CONDITIONAL GO** | Not selected | Kernel 4.9 has the low-level primitives needed (sockets, epoll, futex, ext4/tmpfs/devpts, high-resolution timers). No Buildroot image was built; it would require custom Buildroot packages/overlays for Klipper/Moonraker/Python and a new toolchain/update path. |
| **C — minimal Debian ARM64 chroot** | **CONDITIONAL GO** | Not selected | A chroot does not require the missing namespaces/seccomp; root already runs on the device and `/usr/sbin/chroot` is present (BusyBox applet). It is larger, needs bind mounts, a second dynamic-loader/glibc stack, and 4.9 compatibility of a current Debian userland has not been tested. It offers no advantage over the working A prototype. |

No candidate is technically **NO-GO** from the kernel evidence gathered. **A is the smallest viable candidate demonstrated**, so B and C were not developed further, as instructed.

---

## 2. Platform baseline

### 2.1 Hardware, kernel and ABI

Evidence: [device-baseline.txt](../artifacts/phase0c2/device-baseline.txt), [device-baseline-part2.txt](../artifacts/phase0c2/device-baseline-part2.txt), [kernel-config-4.9.191.txt](../artifacts/phase0c2/kernel-config-4.9.191.txt).

- Allwinner R818, device tree model `t800-sonic_lcd`, 4 × Cortex-A53-class ARMv8 rev4 cores.
- Linux **4.9.191**, aarch64, `PREEMPT`, `HZ=250`, `NO_HZ_IDLE`, `HIGH_RES_TIMERS`, clocksource `arch_sys_counter`, `ARM_ARCH_TIMER`, 4 KiB pages, VA_BITS 39.
- CPU features reported include fp/asimd/aes/pmull/sha1/sha2/crc32.
- OpenWrt/Tina 3.5.1 userspace with device glibc **2.23**:
  - `/lib/ld-linux-aarch64.so.1 -> ld-2.23.so`
  - `/lib/libc.so.6 -> libc-2.23.so`
  - `/lib/libstdc++.so.6 -> libstdc++.so.6.0.22`
  - `/usr/lib/libsodium.so.18` (libsodium 1.0.11)
- `CONFIG_COMPAT=y` (32-bit ARM support), but the selected runtime is ARM64-only.
- Present and useful: `CGROUPS`, `FUTEX`, `EPOLL`, `SIGNALFD`, `TIMERFD`, `EVENTFD`, `INOTIFY_USER`, `DEVTMPFS`, `TMPFS`, `EXT4_FS`, `OVERLAY_FS`, `SQUASHFS`, IPv4/IPv6, Unix sockets.
- Absent from the config: `CONFIG_NAMESPACES`, `CONFIG_SECCOMP`, memory cgroup, `CONFIG_CHECKPOINT_RESTORE`. Linux 4.9 also predates `statx`, `clone3`, `io_uring` and `rseq`.
- The runtime avoids those newer features by using CPython built against glibc 2.17 and the device's existing glibc 2.23 loader.

### 2.2 Memory, storage and mounts

From read-only probes ([device-baseline-part2.txt](../artifacts/phase0c2/device-baseline-part2.txt), [device-rss.txt](../artifacts/phase0c2/device-rss.txt)):

| Resource | Observation |
|---|---|
| RAM | 2,030,720 kB total; 1,476,208 kB `MemAvailable`; swap 0 |
| `/rom` | squashfs 415.5 MiB, 100% used (read-only image) |
| `/overlay` | ext4 282.5 MiB, 17.2 MiB used, **261.3 MiB free** |
| `/mnt/UDISK` | `/dev/by-name/UDISK`, ext4, **5.7 GiB free** (35.3 MiB used), mounted `rw,relatime,data=ordered` |
| `/mnt/exUDISK` | not mounted at probe time |
| Existing service RSS sum | **733.5 MB** across 26 processes in the RSS sample |
| Notable existing processes | QtWebEngine 166.1 MB, qt-browser 99.7 MB, Django workers 74.9/45.4/35.8 MB, four Moonraker processes 34.7–36.8 MB, Klippy 24.5 MB |

The overlay is too small to safely host a second complete Python/runtime stack; `/mnt/UDISK` is the intended placement.

### 2.3 `CLOCK_MONOTONIC` findings

Evidence: [device-clock-probe.txt](../artifacts/phase0c2/device-clock-probe.txt), [device-clock-ctypes.txt](../artifacts/phase0c2/device-clock-ctypes.txt), [device-clock-repeat.txt](../artifacts/phase0c2/device-clock-repeat.txt).

The reported "monotonic resolution" issue is **not a coarse 10 ms timer**. The observed defect is specifically **unreliable `clock_getres` results for dynamic clocks**:

- Python 3.7 `time.get_clock_info('monotonic').resolution` reported `1e-09` consistently over 200 calls; `time.monotonic_ns()` and `time.monotonic()` advance normally.
- Direct libc `clock_getres` for `CLOCK_REALTIME`, `CLOCK_MONOTONIC` and `CLOCK_MONOTONIC_RAW` returned success with clearly invalid values: `tv_sec=0` and `tv_nsec` often far above 1e9 (examples: 637,855,325,417,447,660 ns; 8.74e9 seconds reported by Python's `time.clock_getres`; 4.27e9 seconds in the repeat run). CPU clocks reported 1 ns correctly.
- `clock_gettime` for REALTIME/MONOTONIC/MONOTONIC_RAW returned sane values.
- Measured timing: 100 × 1 ms sleeps had min/median/max 1.025890 / 1.064891 / 1.129142 ms; a 1 s sleep was 1.001133166 s; a 100k-call spin had a minimum delta of 2.083 µs. High-resolution timers are working.
- Klipper `c_helper.so` uses `clock_gettime(CLOCK_MONOTONIC_RAW)` directly and loaded/worked under the device glibc.

**Impact and required condition:** `clock_gettime`, `time.monotonic`, `time.sleep` and Klipper's reactor are not affected by the bad `clock_getres`. However, Python's `asyncio` reads `time.get_clock_info('monotonic').resolution` when constructing its event loop. If a future CPython build receives the same invalid value on the physical kernel, asyncio scheduling could become incorrect. This was not observable in WSL qemu-user (host kernel) or the Debian 4.9.228 test (no vendor bug). **Physical 4.9.191 validation of Python 3.12 asyncio is required; if the invalid value appears, add a small startup guard that substitutes a sane monotonic resolution.**

---

## 3. Upstream versions, commits and constraints

As of **2026-12-19**; saved source metadata: [upstream-metadata.txt](../artifacts/phase0c2/upstream-metadata.txt), [sources/upstream](../sources/upstream).

| Project | Stable used/tested | Current master / latest |
|---|---|---|
| Klipper | tag **v0.14.0**, commit `c9559fa04ec6b11fb1a9a1610903546319fcf310` (2026-11-20) | master `9ef7a5b018ce7e5c35ea1a5f25ffe332d9bf9247` (2026-12-11) |
| Moonraker | tag **v0.11.0**, commit `985c1d0bbeb90bc057d34a232c9dc3b05e0c6c8d` (2026-08-25) | master `73e8d797660c157ba5740820bef4238c5537e731` (2026-12-02) |
| Python | **3.12.16** (python-build-standalone `20261215`; OpenSSL 3.5.10, SQLite 3.55.0) | current stable **3.14.11**; 3.13.18 also available |
| Fluidd | latest release **v1.38.2** (2026-12-10) | — |
| Mainsail | latest release **v2.19.0** (2026-08-27) | — |

Notes:
- Klipper requirements are preserved in [klipper-v0.14.0-requirements.txt](../sources/upstream/klipper-v0.14.0-requirements.txt). For Python ≥3.12 they select `greenlet==3.3.2` and `cffi==2.1.1`; they also pin `Jinja2==2.11.3`, `markupsafe==1.1.1`, `pyserial==3.4`, `python-can==3.3.4`, `setuptools==78.1.1`, `msgspec==0.19.0`.
- Moonraker requirements are in [moonraker-v0.11.0-requirements.txt](../sources/upstream/moonraker-v0.11.0-requirements.txt): `tornado` 6.2–6.5.8, `pyserial==3.4`, `pillow` 9.5–12.3, `streaming-form-data` 1.11–2.1, `distro==1.9.0`, `inotify-simple==2.0.1`, `libnacl==2.1.0`, `paho-mqtt==2.1.0`, `zeroconf` 0.131–0.150, `preprocess-cancellation==0.2.1`, `jinja2==3.1.6`, `dbus-fast` 2.21.3–5.0.22, `apprise` 1.9.3–1.13, `ldap3==2.9.1`, `python-periphery==2.4.1`, `importlib_metadata` 6.7–9.0.
- Moonraker docs state the **minimum supported Python is 3.10**; Python 3.7+ is still described as retained compatibility. Python 3.12.16 was chosen because it is supported, meets Klipper's ≥3.12 branch, and avoids unvalidated Python 3.13/3.14 changes with Klipper's old `Jinja2 2.11.3` / `markupsafe 1.1.1` pins. **3.13.18 and 3.14.11 were not tested.**
- Moonraker's GitHub "latest release" API currently reports the legacy `v0.1.0`; the actual pinned tag archive used is `v0.11.0` at the commit above.
- Klipper `python-can==3.3.4` has **no distribution on PyPI** at test time (verified with pip). Klipper imports CAN support lazily, so the prototype omits this line; **CAN is untested and must be addressed before using CAN MCUs**. This is an upstream packaging defect, not a kernel incompatibility.

Exact installed distribution locks:
- [klipper-lock.txt](../artifacts/phase0c2/proto/reports/klipper-lock.txt)
- [moonraker-lock.txt](../artifacts/phase0c2/proto/reports/moonraker-lock.txt)

---

## 4. Prototype architecture (Candidate A)

The runtime is a self-contained directory tree under `/mnt/UDISK`; no vendor file is replaced. Proposed layout:

```text
/mnt/UDISK/sonicpad-runtime/
  releases/<version>/
    python/                 # python-build-standalone 3.12.16 (glibc >=2.17)
    site/klipper/           # Klipper wheels + private dependencies
    site/moonraker/         # Moonraker wheels + private dependencies
    klipper/klippy/         # Klipper v0.14.0 host code (incl. prebuilt c_helper.so)
    klipper/klipper.dict    # matching host-simulator/linuxprocess dictionary
    moonraker/moonraker/    # Moonraker v0.11.0
    config/                 # separate modern runtime configuration
    tools/                  # probes/diagnostics
    lib/                    # optional private libraries (libsodium etc.)
  current -> releases/<version>
  data/                     # logs, Moonraker database, gcodes
```

- Original `/usr/share/klippy-env`, `/usr/share/moonraker-env`, vendor Python 3.7, Qt, Django, drivers, `/usr/lib` and `/lib` are untouched.
- No compiler is installed or invoked on the target. Klipper's `c_helper.so` is built offline; it has only a `GLIBC_2.17` requirement (`libc.so.6` only).
- The default device glibc 2.23 dynamic loader is used. Python 3.12 and its extension modules were built for glibc 2.17/manylinux2014 compatibility; `libstdc++.so.6` (device `.0.22`), `libz.so.1` and `libsodium.so.18` were present on the device/rootfs.
- Private `libsodium` is **not required for ABI compatibility**: libnacl 2.1.0 loads the device `libsodium.so.18` (1.0.11) and signing/verification works. A newer private libsodium is recommended for maintenance/security, but was not built/tested in this phase.
- Runtime exports `PYTHONDONTWRITEBYTECODE=1` for test determinism and uses an explicit `PYTHONPATH` to the private site directories.
- **Machine provider:** the device runs OpenWrt/procd, not systemd or supervisord. The prototype config uses `[machine] provider: none`; leaving Moonraker's default `systemd_dbus` would be inappropriate on this target. Service control stays with OpenWrt init scripts/vendor Django. This also means Moonraker's own start/stop/reboot endpoints are disabled; validate whether the preserved frontend needs them.

**Coexistence:** the vendor image currently runs its own Klipper/Moonraker on default ports (`/tmp/klippy_uds`, port 7125). The new runtime must not collide with those sockets/ports during side-by-side validation. Use alternate sockets/ports (for example `/tmp/klippy_uds_modern`, port 7135) and switch UI/service endpoints only in a controlled later phase. Do not run both Moonraker instances on the same port or socket.

---

## 5. Tests performed and results

### 5.1 Environment distinction

| Test environment | What it proves | What it does not prove |
|---|---|---|
| **WSL qemu-user** with extracted official 54.20 rootfs (`/root/sp_rootfs`, glibc 2.23) | ARM64 ABI, dynamic linker, Python/requirements, Klipper/Moonraker services and frontend compatibility | Kernel 4.9 behavior; qemu-user used WSL host kernel 6.18 |
| **QEMU full system** with Debian 4.9.228 arm64 kernel + same glibc/Python/runtime (initramfs) | A real Linux 4.9 series kernel boots the userspace; Python/SSL/SQLite and Klipper start | Not vendor 4.9.191; Debian kernel lacks SonicPad-specific patches and the clock bug; emulation is slow |
| **Docker arm64 runtime container** | Reproducible service image and original frontend/Django integration | Kernel/glibc are Debian bookworm container values, not device values |

Physical SonicPad probes were read-only and did not upload the runtime.

### 5.2 Python, CFFI, greenlet, SSL, SQLite

- Extracted CPython **3.12.16** (`aarch64-unknown-linux-gnu-install_only`) runs under qemu-user with device glibc 2.23.
- Imported `ssl`, `sqlite3`, `ctypes`; OpenSSL **3.5.10**, SQLite **3.55.0**; HTTPS works.
- Klipper's CFFI/`c_helper` and greenlet 3.3.2 import and load; greenlet needed device `libstdc++.so.6` (present).
- Klipper `c_helper.so` was built offline in manylinux2014, 417,792 bytes, only `GLIBC_2.17`; no compiler was used at runtime.
- Klipper `--import-test` exits 0.

Evidence: [proto/site](../artifacts/phase0c2/proto/site), [proto/reports/klipper-install-report.json](../artifacts/phase0c2/proto/reports/klipper-install-report.json), [proto/reports/moonraker-install-report.json](../artifacts/phase0c2/proto/reports/moonraker-install-report.json), [proto/build-chelper.log](../artifacts/phase0c2/proto/build-chelper.log), [qemu-logs/klipper-live.log](../artifacts/phase0c2/qemu-logs/klipper-live.log).

### 5.3 Klipper v0.14.0

- Built the matching `klipper.dict` for `test/configs/linuxprocess.config` (supports ADC, GPIO/PWM pins, and the simulated printer config).
- Klipper **batch/simulated batch** using `test/klippy/linuxtest.cfg` with the dictionary:
  - exit 0;
  - `Loaded MCU 'mcu' 149 commands`;
  - `Configured MCU 'mcu' (500 moves)`;
  - `Exiting (print time 1.250s)`.
- Klipper **live API** started under qemu-user with the prebuilt dictionary and API UDS; Klipper's webhooks/Moonraker connected; state reported `Printer is ready` via Moonraker.
- Full simulated printer configuration (Linux-process MCU with Cartesian steppers, extruder, heater bed, fan, virtual SD card) was accepted and started in batch mode.
- Simulated operations via HTTP: `M114`, `G4 P100` accepted; Moonraker reported `extruder.target=200`, `heater_bed.target=60` after the original frontend's preheat action.

Evidence: [qemu-logs/klipper-linux.log](../artifacts/phase0c2/qemu-logs/klipper-linux.log), [qemu-logs/klipper-live.log](../artifacts/phase0c2/qemu-logs/klipper-live.log), [moonraker-http-probe.txt](../artifacts/phase0c2/moonraker-http-probe.txt), [runtime-container.stdout.log](../artifacts/phase0c2/runtime-container.stdout.log).

Limitation: the dictionary debug mode has no real MCU sensor responses, so displayed temperatures stayed at 0 °C; target values and command flow worked. This is an emulator limitation, not a runtime failure.

### 5.4 Moonraker v0.11.0

- All key dependencies imported under the device glibc/qemu-user environment: tornado 6.5.8, Jinja2 3.1.6, MarkupSafe 3.0.4, Pillow 12.2.0, libnacl 2.1.0, dbus-fast 5.0.22, streaming-form-data 2.1.0, zeroconf 0.150.0, apprise 1.13.0, and the `moonraker` package.
- libnacl sign/verify succeeded with the device's libsodium 1.0.11.
- Klipper↔Moonraker communication worked over `/tmp/klippy_uds`:
  - `/server/info`: `klippy_connected: true`, `klippy_state: "ready"`, `failed_components: []`;
  - `/printer/info`: state ready, state message `Printer is ready`;
  - `/printer/gcode/script` accepted `G4 P100` and `M114`;
  - `/access/oneshot_token` returned a token used by the browser/WebSocket flow.
- Full container run also reports Klipper connected and ready; the machine provider was set to `none` for the no-systemd container/minimal-initramfs environment. The original device is OpenWrt, so provider/service-manager choices must be finalized during device integration.

Evidence: [moonraker-http-probe.txt](../artifacts/phase0c2/moonraker-http-probe.txt), [qemu-logs/moonraker-live.log](../artifacts/phase0c2/qemu-logs/moonraker-live.log), [moonraker-container.log](../artifacts/phase0c2/moonraker-container.log).

### 5.5 WebSocket stability and event-loop timers

A dependency-free WebSocket client (`tools/c2_ws_probe.py`) connected to real Moonraker with a one-shot token, issued a JSON-RPC request every 250 ms for 60 s, and recorded responses and notifications.

- Wall time: **60.15 s**
- Responses: **243**
- Server `notify_proc_stat_update` notifications: **60** (1 Hz, as expected)
- Errors/disconnects: **0**
- RTT: min **4.31 ms**, p50 **5.02 ms**, p95 **7.08 ms**, max **89.17 ms**

This demonstrates functional long-lived WebSocket stability and a working asyncio/Tornado event loop in the qemu-user prototype. It is **not** a real-time benchmark of the R818 or Linux 4.9.191; the physical clock condition above must still be tested.

Evidence: [ws-probe-60s.json](../artifacts/phase0c2/ws-probe-60s.json), [ws-probe-60s.stdout.txt](../artifacts/phase0c2/ws-probe-60s.stdout.txt), [tools/c2_ws_probe.py](../tools/c2_ws_probe.py).

### 5.6 Full-system Linux 4.9 (Debian 4.9.228)

A QEMU `virt` ARM64 machine booted the Debian 9 **4.9.228** arm64 kernel with a minimal initramfs containing the device glibc 2.23 libraries, busybox, the same CPython 3.12.16 and runtime bundle.

Verified:
- Kernel boots to `/init`; `uname -a` reports `4.9.0-13-arm64 ... 4.9.228-1`.
- Python 3.12.16 runs; OpenSSL 3.5.10 and SQLite 3.55.0 import.
- Klipper starts, loads the simulated MCU dictionary and logs `Configured MCU 'mcu' (500 moves)`.
- With a pre-seeded Moonraker UUID and precompiled bytecode, Moonraker starts, logs component loads (`secrets`, `template`, `klippy_connection`) and remains running. **It did not reach HTTP listening within the 120 s test window under qemu-system TCG**; the HTTP probe returned connection refused. No kernel panic, missing-syscall error or Python import error was observed.
- Without the pre-seeded UUID the Moonraker process remained alive without a log file, consistent with blocking on early-startup randomness in a VM with no seeded CRNG; this is an offline QEMU environment issue, not a target-device result.

Evidence: [qemu-logs/qemu49-full.log](../artifacts/phase0c2/qemu-logs/qemu49-full.log), [tools/c2_build_full_initramfs.sh](../tools/c2_build_full_initramfs.sh).

**Conclusion:** Linux 4.9-series kernel compatibility is demonstrated for Python 3.12, SSL/SQLite and Klipper startup. Moonraker's full HTTP readiness on 4.9 was not reached under emulation; this is a practical emulation limitation/unknown, not evidence of a kernel incompatibility. **The exact vendor 4.9.191 kernel was not booted in QEMU.**

### 5.7 Original Creality frontend and vendor Django backend

Setup: the unmodified vendored `fluidd-pad` bundle and the vendor Python 3.7/Django app from the extracted 54.20 rootfs were run in the Phase 0B containers against the modern runtime **container** (Debian glibc), not the qemu-user/device-glibc stack. The frontend talked directly to modern Moonraker on port 7125 through a small reverse proxy; the vendor Django app served `/settings` and preset data. Its hardware command shims and its local mock Moonraker are test scaffolding only.

Results:
- The original QML shell loaded the original frontend (`fluidd-pad-new` title) and routed to: **Home, PreHeat, File, networkSetting, configWifi, wiredNetwork, deviceInfo, Control, Configure**.
- Home and settings pages rendered. Printer data came from real Moonraker/Klipper objects: toolhead, heated bed, extruder, virtual SD card, print_stats, etc.
- Real WebSocket connection from the original QtWebEngine page was accepted (`klippyReady=true`, `socketConnected=true`, `apiConnected=true`).
- Clicking the original **PreHeat PLA** control sent **`M104 S200`** and **`M140 S60`** to the real modern Moonraker; Klipper received them and queried targets showed 200/60 °C.
- Displayed temperatures were 0/0 °C because the simulator has no real MCU sensor responses, not because the frontend disconnected.

Compatibility issues found and handled for the test:
1. **Stock Moonraker v0.11.0 rejects the original frontend's custom `CXSW-OS-LANG` request header in CORS preflight.** The original frontend's CORS check failed until a reverse proxy injected an allowlist including `CXSW-OS-LANG`. The added [nginx-moonraker-cors.conf](../tests/portable-shell/nginx-moonraker-cors.conf) handles this without modifying Moonraker or the frontend. This proxy (or an equivalent allowlist at the device's nginx) is required for the preserved frontend.
2. The frontend's first-run reads of optional namespaces (`/server/database/item?namespace=fluidd&key=...`) returned 404 because those namespaces did not exist. Pages still worked; seed the namespaces or ignore during integration.
3. The test used the Phase 0B vendor Django container with command shims; it is representative API/UI compatibility, not a new physical-hardware test. Its own mock Moonraker remained inside the backend container, so Django-internal Moonraker calls were not fully rerouted to the modern runtime; the original frontend's printer/WebSocket traffic was confirmed against the modern runtime by the runtime access log and Klipper target state.

Evidence: [frontend-runtime-routes.txt](../artifacts/phase0c2/frontend-runtime-routes.txt), [frontend-runtime-preheat.txt](../artifacts/phase0c2/frontend-runtime-preheat.txt), [ui-shell-live.log](../artifacts/phase0c2/out/ui-shell-live.log), [ui-ready.txt](../artifacts/phase0c2/out/ui-ready.txt), [runtime-container.stdout.log](../artifacts/phase0c2/runtime-container.stdout.log), screenshots under [artifacts/phase0c2/out](../artifacts/phase0c2/out).

### 5.8 Reproducibility and no-compiler check

- All Python dependency versions are pinned in the generated lock files and pip install reports; wheels needing aarch64 cp312 builds were built in manylinux2014.
- The runtime contains prebuilt `c_helper.so`; Klipper started in a container with no compiler installed and did not attempt to compile it. The `c_helper` binary requires only `GLIBC_2.17`.
- A clean runtime bundle is **71 MB compressed** (gzip/tar) / **226 MB apparent** / **247 MB on ext4**; see [RESOURCE_BUDGET.md](RESOURCE_BUDGET.md) for breakdown.
- Exact build steps are in [REPRODUCIBLE_BUILD.md](REPRODUCIBLE_BUILD.md).

---

## 6. Kernel compatibility analysis

### 6.1 Required and absent kernel features

| Area | Device 4.9.191 | Runtime need | Result |
|---|---|---|---|
| Process/threads/futex | Present (`FUTEX`) | Python threads, asyncio | Supported |
| Socket/Unix domain sockets | Present (network stack built-in) | Klipper UDS, Tornado, WebSocket | Supported |
| I/O multiplexing/timers | `EPOLL`, `TIMERFD`, `SIGNALFD`, `EVENTFD`, high-resolution timers | asyncio/Tornado/Klipper | Supported |
| Filesystem | ext4, tmpfs, devpts, overlayfs, squashfs, inotify | runtime on ext4 UDISK, temp files, config watching | Supported |
| Namespaces/containers | `CONFIG_NAMESPACES` absent, seccomp absent | Candidate A does not use namespaces | Not required; candidate C would need only chroot, not namespaces |
| Memory cgroup | no memcg controller | no hard memory limit; use monitoring | Constraint, not blocker |
| New syscalls (`statx`, `clone3`, `io_uring`, `rseq`) | absent (pre-4.11/5.x features) | CPython 3.12 standalone built for glibc 2.17 avoids requiring them | No failure observed in qemu-user or 4.9.228 tests |
| glibc | 2.23; loader `ld-linux-aarch64.so.1` | Python binary and wheels max `GLIBC_2.17`; c_helper max `GLIBC_2.17`; greenlet needs device libstdc++.so.6 | Compatible in tested environments |
| `clock_getres` | returns invalid values for dynamic clocks | Runtime uses `clock_gettime`; asyncio reads `time.get_clock_info('monotonic').resolution` | **Residual risk; physical test/guard required** |
| 32-bit compatibility | `CONFIG_COMPAT=y` | not used | Not required |

### 6.2 Dynamic linker and libraries

- Device loader: `/lib/ld-linux-aarch64.so.1` (glibc 2.23).
- Python 3.12.16: standalone aarch64 build, tested under device glibc; OpenSSL/SQLite linked as bundled/private dependencies.
- c_helper: `NEEDED libc.so.6`; only `GLIBC_2.17` version references.
- greenlet 3.3.2: needs `libstdc++.so.6`, `libgcc_s.so.1`, `libc.so.6`, `libm.so.6`, `ld-linux-aarch64.so.1`; device `/lib/libstdc++.so.6.0.22` satisfied it. This was explicitly confirmed by adding libstdc++ to the 4.9 initramfs after an initial `libstdc++.so.6: cannot open shared object file` failure (the 4.9 full-system result then progressed past the import).
- Pillow wheels bundle their private shared libraries; `libz.so.1` (device 1.2.8) was added to the 4.9 initramfs.
- libnacl: `ctypes.util.find_library('sodium')` behavior is environment-dependent. On WSL qemu-user it found a host library path and needed a test-only alias to the device `.so.18`; in the full-system environment the device `.so.18` was available. On the actual target, verify the loader/find_library path and, if desired, bundle a newer private libsodium with an explicit loader path. Signs/verify with 1.0.11 passed.

### 6.3 QEMU-user vs full-system and the exact device kernel

- qemu-user validates **ARM64 userspace**, dynamic linking and the service stack but uses the host Linux 6.18 kernel. It cannot validate `CONFIG_NAMESPACES` absence, vendor timer code, or 4.9 syscall fallbacks.
- QEMU-system with Debian 4.9.228 validates a real 4.9 kernel series and boot path; it is **not** the vendor 4.9.191 tree and lacks the vendor clock anomaly. Its TCG performance is too slow for practical Moonraker HTTP timing.
- The only exact 4.9.191 evidence is the read-only physical baseline and `/proc/config.gz` capture. No runtime was uploaded or executed there.

---

## 7. Resource and maintenance feasibility

Detailed numbers are in [RESOURCE_BUDGET.md](RESOURCE_BUDGET.md). Summary:

- Runtime footprint: **226 MB apparent / 247 MB on ext4 / 71 MB compressed tar.gz** (without a kernel/initramfs). The device UDISK has 5.7 GiB free; the overlay has only 261 MiB free. **Place the runtime on UDISK.**
- Memory: in the qemu-user container, Klipper RSS was **88,516 kB** and Moonraker RSS **125,168 kB** (about **209 MiB total**, including the qemu-aarch64 wrapper overhead; likely an upper bound). The device baseline has 1.476 GiB available RAM and no swap. Idle coexistence appears feasible, but physical measurement under load is required. Replacing the vendor Klipper/Moonraker rather than duplicating them is preferable.
- CPU/timing: no representative target benchmark was possible without writing to the device. The clock probes and WebSocket test show the event loop is functional in emulation; real-time printer control requires verification on hardware.
- Upgrades: keep versioned releases under UDISK, switch a `current` symlink for rollback, keep config/data separate, ship prebuilt wheels/c_helper (no compiler), and pin commits. A new runtime must not write into `/usr` or vendor environment trees.
- Recovery: the prior phase established that stock `swupdate`/recovery can erase UDISK with a full factory reset. A runtime stored on UDISK must be reinstalled after such a reset; include it in the backup/recovery plan. This is not yet implemented.
- Independent libraries: Python and the site packages are private. System glibc/loader, libstdc++, libz and libsodium are currently shared with the device; optional private copies can be added later. The chosen ABI (glibc 2.17 build baseline) intentionally avoids requiring newer system glibc.

---

## 8. Remaining hardware-only blockers and conditions

1. **Physical runtime acceptance on Linux 4.9.191 / glibc 2.23**: execute the prepared bundle under a controlled, non-persistent test plan; compare to the qemu-user results. No device writes were made in this phase.
2. **Clock-resolution guard**: validate Python 3.12 `time.get_clock_info('monotonic')` and asyncio on the physical kernel; add a guard if the invalid `clock_getres` data leaks into `_clock_resolution`.
3. **Real MCU/Serial and CAN**: dictionary/simulator operation is demonstrated; physical MCU communication, real sensors/heaters, USB serial, and CAN (which has the missing `python-can==3.3.4` dependency) are untested.
4. **Frontend CORS/reverse-proxy integration**: preserve the original frontend's `CXSW-OS-LANG` header through the device's nginx or equivalent; seed optional UI database namespaces; validate full UI flows against the real runtime on hardware.
5. **Service integration/coexistence**: choose alternate sockets/ports for side-by-side validation, then a controlled cutover from vendor Klipper/Moonraker; avoid duplicate 7125/`/tmp/klippy_uds` use.
6. **Recovery/upgrade plan**: decide how a UDISK runtime survives or is reinstalled after factory reset/recovery; implement versioned releases, checksums, rollback and maybe alternate storage.
7. **Physical resource validation**: measure RAM, CPU and storage under printing, WebSocket and OctoPrint/slicer load; no swap exists.
8. **Phase 0C-1 gate remains**: physical USB installation and A/B update acceptance are still open and out of scope here. Do not treat this runtime result as firmware-flash approval.
9. **No on-device compiler**: future updates that change native dependencies must be built offline in the pinned manylinux environment; `c_helper.so` and wheels must remain glibc-2.17-compatible.

---

## 9. Recommendation

**Proceed with Candidate A** as the modern printing runtime architecture for the next integration phase. It is the smallest demonstrated option, requires no compiler on the device, preserves the original OS and vendor applications, communicates correctly with Klipper and Moonraker, and works with the preserved Creality frontend after the CORS reverse-proxy compatibility fix.

Do not treat this as a production GO yet. Exit Phase 0C-2 with **Candidate A: GO for architecture selection; production rollout: CONDITIONAL GO** pending the physical 4.9.191 and hardware tests above. Candidate B remains a conditional fallback if a completely new minimal userspace becomes desirable; Candidate C is not recommended because it is larger and adds chroot complexity without solving a demonstrated blocker.

---

## 10. Evidence index

- Platform/clock: [device-baseline.txt](../artifacts/phase0c2/device-baseline.txt), [device-baseline-part2.txt](../artifacts/phase0c2/device-baseline-part2.txt), [device-rss.txt](../artifacts/phase0c2/device-rss.txt), [device-clock-probe.txt](../artifacts/phase0c2/device-clock-probe.txt), [device-clock-ctypes.txt](../artifacts/phase0c2/device-clock-ctypes.txt), [device-clock-repeat.txt](../artifacts/phase0c2/device-clock-repeat.txt), [kernel-config-4.9.191.txt](../artifacts/phase0c2/kernel-config-4.9.191.txt).
- Upstream: [upstream-metadata.txt](../artifacts/phase0c2/upstream-metadata.txt), [sources/upstream](../sources/upstream).
- Prototype logs: [qemu-logs](../artifacts/phase0c2/qemu-logs), [moonraker-http-probe.txt](../artifacts/phase0c2/moonraker-http-probe.txt), [ws-probe-60s.json](../artifacts/phase0c2/ws-probe-60s.json), [runtime-container.stdout.log](../artifacts/phase0c2/runtime-container.stdout.log).
- Frontend/Django: [frontend-runtime-routes.txt](../artifacts/phase0c2/frontend-runtime-routes.txt), [frontend-runtime-preheat.txt](../artifacts/phase0c2/frontend-runtime-preheat.txt), screenshots in [artifacts/phase0c2/out](../artifacts/phase0c2/out).
- Build artifacts and locks: [proto](../artifacts/phase0c2/proto), [runtime-bundle.tar.gz](../artifacts/phase0c2/runtime-bundle.tar.gz) (SHA256 `c6bd65dc780b03af886e41bc504b5ccf70d18ea4873cbb547adfc8fb3ca494c4`), [SHA256SUMS-inputs.txt](../artifacts/phase0c2/SHA256SUMS-inputs.txt).
- Companion deliverables: [RUNTIME_COMPATIBILITY_MATRIX.md](RUNTIME_COMPATIBILITY_MATRIX.md), [RESOURCE_BUDGET.md](RESOURCE_BUDGET.md), [REPRODUCIBLE_BUILD.md](REPRODUCIBLE_BUILD.md).
