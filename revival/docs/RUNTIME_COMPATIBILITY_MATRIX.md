# SonicPad Revival — Phase 0C-2 Runtime Compatibility Matrix

**Date:** 2026-12-19  
**Scope:** Klipper current stable, Moonraker current stable, modern CPython, Python/native dependencies, preserved Creality frontend and Django backend against the SonicPad platform baseline.  
**Status legend:** ✅ pass in stated environment · ⚠️ pass with condition/known gap · ❌ failure · ⬜ not tested.

Physical device = Allwinner R818, Linux 4.9.191, glibc 2.23, 2 GB RAM, UDISK ext4. No runtime was installed on the physical device. Tests used qemu-user with the extracted 54.20 rootfs (host kernel), a full QEMU system with Debian 4.9.228, and an arm64 Docker container for frontend integration. See [PHASE0C2_RUNTIME_REPORT.md](PHASE0C2_RUNTIME_REPORT.md).

## 1. Platform and kernel

| Requirement | Source/constraint | Evidence/result | Verdict |
|---|---|---|---|
| ARM64 userspace ABI | Device kernel aarch64; Python/Klipper/Moonraker aarch64 | Python 3.12 and services ran under qemu-user + device loader/glibc, and in QEMU 4.9.228 | ✅ |
| Linux 4.9.191 exact kernel | Physical device only; read-only baseline | `/proc/config.gz`, uname, glibc; runtime not executed on device | ⬜ physical validation required |
| Linux 4.9 series full system | Compatible Debian 4.9.228 kernel | Python 3.12, SSL/SQLite, Klipper started; Moonraker initialized components but did not reach HTTP within 120 s under TCG | ⚠️ partial; emulation/speed limitation |
| glibc 2.23 dynamic loader | `/lib/ld-linux-aarch64.so.1 -> ld-2.23.so` | Python binary and c_helper need max `GLIBC_2.17`; Python and cffi/greenlet loaded with device glibc | ✅ |
| `clock_gettime(CLOCK_MONOTONIC)` | Klipper reactor/timers, Python monotonic | Device: 2.083 µs minimum spin delta; 1 ms sleep median 1.0649 ms; 1 s sleep 1.001133 s | ✅ |
| `clock_gettime(CLOCK_MONOTONIC_RAW)` | Klipper `c_helper` `get_monotonic()` | c_helper loaded and `get_monotonic()` worked; device gettime sane | ✅ |
| `clock_getres` for dynamic clocks | Python `clock_get_info`/asyncio; diagnostics | Device returns invalid/uninitialized-looking values; `time.clock_getres` huge values; `get_clock_info` reported 1 ns consistently on vendor Python 3.7 | ⚠️ defect confirmed; CPython 3.12 asyncio guard/physical validation required |
| High-resolution timers | Kernel config `HIGH_RES_TIMERS=y`, arch timer | Real sleeps/spins consistent with high-resolution timing | ✅ |
| epoll/futex/eventfd/timerfd/signalfd | asyncio/Tornado/Klipper | Present in kernel config; services worked | ✅ |
| Unix-domain sockets | Klipper API UDS, Moonraker | Klipper/Moonraker communication passed | ✅ |
| devpts/tmpfs | Klipper `-I` PTY; runtime temp files | Full-system initramfs mounted devpts/tmpfs after fix; Klipper socket creation succeeded | ✅ |
| ext4/tmpfs/overlayfs/inotify | UDISK, runtime data, config watching | Present; UDISK ext4 5.7 GiB free | ✅ |
| Namespaces / seccomp / memcg / checkpoint | Kernel config | Not present | ✅ not required by Candidate A; ⚠️ impacts containers/sandboxing and Candidate B/C design |
| `statx`, `clone3`, `io_uring`, `rseq` | Newer kernel APIs | Absent (4.9) | ✅ Python glibc-2.17 build avoids requiring them in tested paths |
| 32-bit ARM compat | `CONFIG_COMPAT=y` | Not used by runtime | ⬜ not needed |

## 2. Python and native dependencies

| Component/version | Constraint | Evidence/result | Verdict |
|---|---|---|---|
| CPython **3.12.16** (`python-build-standalone 20261215`) | Current supported Python; Klipper ≥3.12 marker branch | Runs under device glibc; OpenSSL 3.5.10, SQLite 3.55.0; HTTPS works | ✅ |
| CPython 3.13.18 / 3.14.11 | Current newer Python versions | Not tested; Klipper pins old Jinja2/MarkupSafe | ⬜ |
| cffi **2.1.1** | Klipper `chelper`, Python ≥3.12 | aarch64 wheel installed; Klipper c_helper loaded | ✅ |
| greenlet **3.3.2** | Klipper reactor, Python ≥3.12 | No manylinux2014 cp312 wheel found; built from source; requires device `libstdc++.so.6`; import and Klipper worked | ✅ with device libstdc++ |
| MarkupSafe **1.1.1** | Klipper Jinja2 2.11.3 pin | Built from source for cp312; imports | ✅ |
| Jinja2 **2.11.3** | Klipper pin | Imports; used by Klipper | ✅ |
| msgspec **0.19.0** | Klipper optional webhooks dependency | aarch64 wheel installed; imported | ✅ |
| pyserial **3.4** | Both projects | Installed; imports | ✅ |
| setuptools **78.1.1** | Klipper Python ≥3.12 pin | Installed; imports | ✅ |
| python-can **3.3.4** | Klipper CAN path | **No matching distribution on PyPI at test time**; omitted; Klipper CAN import is lazy | ❌ dependency unavailable / ⬜ CAN untested |
| Python `ssl`, `sqlite3`, `ctypes`, stdlib | Runtime | Imported; SSL/SQLite versions above; ctypes loaded device glibc libs | ✅ |
| Python standard `asyncio` | Moonraker/Tornado | WebSocket stress passed under qemu-user; reads `time.get_clock_info('monotonic').resolution` | ⚠️ vendor clock_getres risk |
| pip install reproducibility | Exact versions | Locks and install reports captured | ✅ |

## 3. Klipper v0.14.0

| Item | Evidence/result | Verdict |
|---|---|---|
| Pinned source `c9559fa04ec6b11fb1a9a1610903546319fcf310` | Tarball SHA256 `ab4d61…b1d03`; source extracted and used | ✅ |
| `klippy.py --import-test` | Exit 0 under qemu-user/device glibc | ✅ |
| Matching `klipper.dict` | Built from `test/configs/linuxprocess.config`; has ADC, Linux-process pins, 149 commands | ✅ |
| c_helper | Offline-built 417,792-byte `.so`; `NEEDED libc.so.6`, only `GLIBC_2.17`; no compiler needed at runtime | ✅ |
| Klipper batch/simulator | `test/klippy/linuxtest.cfg` + dictionary: `Configured MCU 'mcu' (500 moves)`, exit 0 | ✅ |
| Klipper live API | Started, configured simulated MCU; API ready; Moonraker connected | ✅ |
| Klipper full simulated printer config | Linux-process pins, steppers, extruder, heater bed, fan, virtual SD accepted | ✅ |
| Klipper on Linux 4.9 full system | Started and configured simulated MCU with Debian 4.9.228 kernel | ✅ |
| Klipper with physical MCU/serial/CAN | No hardware access during this phase | ⬜ |
| Klipper USB/accelerometer/advanced hardware modules | Not exercised | ⬜ |

## 4. Moonraker v0.11.0

| Item | Evidence/result | Verdict |
|---|---|---|
| Pinned source `985c1d0bbeb90bc057d34a232c9dc3b05e0c6c8d` | Tarball SHA256 `bba904…18ab3`; tag object `68db047…` points at commit | ✅ |
| Dependency imports | tornado 6.5.8, Jinja2 3.1.6, MarkupSafe 3.0.4, Pillow 12.2.0, libnacl 2.1.0, dbus-fast 5.0.22, streaming-form-data 2.1.0, zeroconf 0.150.0, apprise 1.13.0, moonraker | ✅ |
| libnacl sign/verify | Works with device `libsodium.so.18` (1.0.11) under device glibc and qemu-user | ✅ current ABI; ⚠️ libsodium 1.0.11 is old |
| Klipper UDS connection | `/server/info`: `klippy_connected=true`, `klippy_state=ready`, no failed components | ✅ |
| HTTP API | `/server/info`, `/printer/info`, `/printer/objects/list`, `/printer/objects/query`, `/server/gcode_store`, `/access/oneshot_token`; preheat commands reached Klipper | ✅ |
| WebSocket | 60 s, 243 responses, 60 `notify_proc_stat_update` notifications, 0 errors; p50 5.02 ms / p95 7.08 ms under qemu-user | ✅ functional; ⚠️ not target timing |
| Machine provider in no-systemd test | Set to `provider: none` for container/minimal VM; full-system provider `none` loaded. OpenWrt has neither systemd nor supervisord, so `none` is the recommended starting point (service control stays with OpenWrt); this disables Moonraker's own service-management endpoints. | ✅ for test; ⚠️ service-management feature trade-off; ⬜ device provider check |
| `ip` command for machine network | Debian slim container lacked `ip`; installing `iproute2` removes error; device has BusyBox `ip` | ⚠️ packaging prerequisite |
| DBus system bus | WSL qemu-user had DBus; container/minimal VM provider `none`; no runtime fatal errors observed | ⚠️ final device DBus/service manager must be checked |
| Moonraker full HTTP on 4.9 QEMU system | Components initialized; not listening within 120 s under TCG | ⬜ physical/emulation follow-up |
| Python requirement | Upstream docs minimum Python 3.10; tested 3.12.16 | ✅ |

## 5. Frontends and preserved Creality services

| Component | Evidence/result | Verdict |
|---|---|---|
| Original Creality `fluidd-pad` bundle | Original QML shell loaded `fluidd-pad-new`; routes Home/PreHeat/File/networkSetting/configWifi/wiredNetwork/deviceInfo/Control/Configure all rendered | ✅ |
| Original frontend ↔ modern Moonraker WebSocket | Real WebSocket accepted in the arm64 container runtime (Debian glibc): `klippyReady=true`, `socketConnected=true`, `apiConnected=true` | ✅ with proxy; ⬜ same test under device glibc/Target |
| Original frontend ↔ modern Moonraker HTTP | Printer state objects available (container runtime); preheat click sent `M104 S200` / `M140 S60`; Klipper target objects updated. Displayed temperatures stayed 0/0 because the simulator has no MCU sensor replies. | ✅ functional; ⬜ physical |
| `CXSW-OS-LANG` CORS header | Stock Moonraker v0.11.0 preflight rejects it; nginx reverse proxy allowlist fixes it | ⚠️ required compatibility shim |
| Optional frontend database namespaces (`fluidd`) | `/server/database/item?namespace=fluidd...` returned 404 first run; pages still worked | ⚠️ seed or accept non-critical gap |
| Vendor Django backend | Phase 0B vendor Python 3.7/Django app ran unchanged with hardware/mock shims; served settings and preset requests; frontend navigation worked. Django-internal Moonraker calls were not fully rerouted to the modern runtime in this test. | ✅ representative; ⬜ full Django↔runtime/real-hardware paths |
| Vendor Python/Qt/Django/drivers/system libs | Not modified; runtime is separate tree | ✅ preserved |
| Fluidd v1.38.2 | Version identified; not exercised in Phase 0C-2 | ⬜ |
| Mainsail v2.19.0 | Version identified; not exercised in Phase 0C-2 | ⬜ |

## 6. Resource and maintenance fit

| Requirement | Evidence/result | Verdict |
|---|---|---|
| Runtime extracted size | 226 MB apparent / 247 MB on ext4; clean tar.gz 71 MB | ✅ fits UDISK 5.7 GiB free |
| Placement | Overlay has 261 MB free; UDISK is the large writable ext4 partition | ⚠️ must use UDISK, not overlay |
| Patch-free system libraries | Runtime uses device glibc/loader, libstdc++, libz, libsodium; Python packages private | ✅ current test; optional private libs recommended |
| No on-device compiler | c_helper and wheels prebuilt; container runs without gcc | ✅ |
| Version pinning / rollback | Lock files, tarball SHA256s, versioned release design | ✅ documented; ⬜ device implementation |
| Memory headroom | Baseline `MemAvailable` 1,476,208 kB; container Klipper+Moonraker RSS ~209 MiB including qemu wrapper; no swap | ✅ apparent headroom; ⬜ physical load test |
| Upgrade isolation | Separate Python/site dirs; original vendor env untouched | ✅ by design/prototype layout |
| Factory reset/recovery | Prior phase: full recovery can erase UDISK; runtime would need reinstall | ⬜ must be planned |

## Summary decision

- **A:** selected; compatibility proven in qemu-user with device glibc, and partially on a 4.9.228 full system.
- **B / C:** plausible but not selected; see report for early checks.
- **Physical-device gate:** every ⬜ item above is a remaining validation obligation, not a demonstrated failure.
