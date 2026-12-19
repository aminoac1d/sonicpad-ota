# SonicPad Revival — Phase 0C-2 Resource Budget

**Date:** 2026-12-19  
**Basis:** Read-only SonicPad baseline plus the offline Candidate A prototype. No runtime was installed on the physical device.  
**Related:** [PHASE0C2_RUNTIME_REPORT.md](PHASE0C2_RUNTIME_REPORT.md), [RUNTIME_COMPATIBILITY_MATRIX.md](RUNTIME_COMPATIBILITY_MATRIX.md), [REPRODUCIBLE_BUILD.md](REPRODUCIBLE_BUILD.md).

## 1. Target baseline

| Resource | Baseline observation | Evidence |
|---|---:|---|
| RAM total | 2,030,720 kB (≈1.94 GiB) | [device-baseline-part2.txt](../artifacts/phase0c2/device-baseline-part2.txt) |
| MemAvailable | 1,476,208 kB (≈1.41 GiB) | same |
| Swap | 0 kB | same |
| `/rom` squashfs | 415.5 MiB, 100% used | same |
| `/overlay` ext4 (`rootfs_data`) | 282.5 MiB total, 17.2 MiB used, **261.3 MiB free**; mounted on `/` overlay | same |
| `/mnt/UDISK` ext4 | 5.7 GiB size, 35.3 MiB used, **5.7 GiB free** (1% used); `rw,relatime,data=ordered` | same |
| Existing service RSS sum | **733.5 MB** (26 processes sampled) | [device-rss.txt](../artifacts/phase0c2/device-rss.txt) |
| Notable existing processes | QtWebEngine 166.1 + 52.2 + 30.0 MB, qt-browser 99.7 MB, Django 74.9 + 45.4 + 35.8 MB, four Moonraker processes 34.7–36.8 MB, Klippy 24.5 MB | same |
| CPU/timing | 4 ARMv8 cores, `HZ=250`, `HIGH_RES_TIMERS`, `NO_HZ_IDLE`, `arch_sys_counter`; 2.083 µs minimum monotonic spin delta; 1 ms sleep median 1.0649 ms | [device-clock-probe.txt](../artifacts/phase0c2/device-clock-probe.txt), [kernel-config-4.9.191.txt](../artifacts/phase0c2/kernel-config-4.9.191.txt) |

The overlay is not a viable home for the modern runtime: it has only 261 MiB free and already carries the writable system overlay. **Use `/mnt/UDISK`.**

## 2. Candidate A runtime footprint

Measured from the clean runtime tree (Python 3.12.16 + Klipper v0.14.0 + Moonraker v0.11.0 + private site packages + configs/tools + prebuilt c_helper + dictionary). The tree was measured both by apparent bytes, ext4 allocation, and gzip/tar compression.

| Component | Apparent size | Notes |
|---|---:|---|
| Private CPython 3.12.16 (`python/`) | 141 MiB | Full install-only distribution; not stripped of optional/test content. |
| Klipper site packages (`site/klipper/`) | 16 MiB | greenlet, cffi, Jinja2, MarkupSafe, msgspec, pyserial, setuptools, etc. |
| Moonraker site packages (`site/moonraker/`) | 66 MiB | 33 installed distributions; Pillow bundles its private libs. |
| Klipper host code + dictionary (`klipper/`) | 2.4 MiB | Klippy sources, c_helper, dictionary. |
| Moonraker package (`moonraker/`) | 1.4 MiB | Moonraker Python package. |
| Configs/tools/empty data dirs | < 0.1 MiB | Modern runtime config only. |
| **Runtime total** | **226 MiB apparent** | **247 MiB allocated on ext4**. |
| **Compressed bundle** | **71 MiB** (`.tar.gz`) | SHA256 `c6bd65dc780b03af886e41bc504b5ccf70d18ea4873cbb547adfc8fb3ca494c4` |

Reference artifacts:
- [runtime-bundle.tar.gz](../artifacts/phase0c2/runtime-bundle.tar.gz) — 71 MiB.
- [proto/site/klipper](../artifacts/phase0c2/proto/site/klipper), [proto/site/moonraker](../artifacts/phase0c2/proto/site/moonraker), [proto/reports](../artifacts/phase0c2/proto/reports).
- [proto/build-chelper.log](../artifacts/phase0c2/proto/build-chelper.log): c_helper 417,792 bytes; only `GLIBC_2.17`.
- [proto/reports/klipper-install-report.json](../artifacts/phase0c2/proto/reports/klipper-install-report.json), [proto/reports/moonraker-install-report.json](../artifacts/phase0c2/proto/reports/moonraker-install-report.json).
- Full-system initramfs (not the deployment format) was 83 MiB compressed for comparison; it adds busybox, glibc, libstdc++, libz, libsodium, etc.

Notes:
- The 226/247 MiB figures are for the complete demonstration bundle. Production packaging can remove unneeded CPython test/optional content and reduce size, but no measured stripped figure is claimed here.
- A second copy of the runtime for rollback would cost roughly the same. Three releases plus logs/data would still fit easily under the 5.7 GiB free UDISK; reserve capacity for user files and print history.
- The tar.gz compression ratio is not a deployment requirement; the UDISK stores the extracted tree.

## 3. Memory budget

### 3.1 Observed prototype memory

Measured inside the arm64 runtime container after `/server/info` was available, with both services running. Values are from `/proc/<pid>/status` for the qemu-aarch64 wrapper processes; they include qemu-user translation/host overhead and are therefore **an upper-bound approximation** for native ARM64 execution.

| Process | RSS | VSZ | Threads |
|---|---:|---:|---:|
| Klipper (Python 3.12.16) | 88,516 kB | 805,204 kB | 9 |
| Moonraker (Python 3.12.16) | 125,168 kB | 721,896 kB | 5 |
| **Klipper + Moonraker** | **213,684 kB ≈ 209 MiB** | — | — |

Evidence: [runtime-memory.txt](../artifacts/phase0c2/runtime-memory.txt).

Full-system Linux 4.9.228 guest reported virtual sizes (not RSS) of about 190 MB for Klipper and 114 MB for Moonraker in the stopped-Moonraker-startup state; that is not a substitute for target RSS. See [qemu-logs/qemu49-full.log](../artifacts/phase0c2/qemu-logs/qemu49-full.log).

### 3.2 Fit against target headroom

- Baseline `MemAvailable`: 1,476,208 kB.
- Conservative modern runtime addition: ~209 MiB (container/qemu measure), which would leave roughly 1.2 GiB available if no other memory pressure occurs.
- This is an **idle/functional** estimate. No swap exists, so printing + web UI + slicer/upload load must be measured on the physical device.
- The device currently runs multiple Moonraker processes (four observed at 34.7–36.8 MB each in the RSS sample) and vendor Klippy. Long-term coexistence with both stacks is likely unnecessary. Replacing vendor Klipper/Moonraker reduces memory pressure relative to running both; side-by-side validation should be time-boxed.
- Memory cgroup is absent in the kernel (`CONFIG_MEMCG` not present), so no kernel per-service hard limit is available. Use process monitoring and tested maximum sizes.

## 4. Storage placement and rollback design

### 4.1 Placement

| Location | Free space | Suitability |
|---|---:|---|
| `/overlay` | 261.3 MiB | Not recommended: nearly all free space would be consumed; also writable system overlay. |
| `/mnt/UDISK` | 5.7 GiB | **Recommended**: large ext4 data partition with ample free space; runtime can be isolated under its own directory. |
| `/rom` | 0 free | Read-only squashfs; not writable. |
| `/mnt/exUDISK` | unmounted | Not present for test; not a dependable default. |

### 4.2 Proposed layout

```text
/mnt/UDISK/sonicpad-runtime/
  releases/
    2026.12.19-a/
      python/
      site/klipper/
      site/moonraker/
      klipper/
      moonraker/
      config/
      tools/
      lib/
    2026.12.19-b/...
  current -> releases/2026.12.19-a
  data/
    logs/
    moonraker/
    gcodes/
```

Rollback: atomically repoint `current` (or the service unit's `RUNTIME_ROOT`) to the previous release; restart only the modern services. Do not modify vendor `/usr/share/klippy-env`, `/usr/share/moonraker-env`, `/usr/share/klipper`, `/usr/share/moonraker`, or `/usr/share/creality-env`.

### 4.3 Matching/private libraries

The prototype uses these system libraries from the device:
- glibc 2.23 + `/lib/ld-linux-aarch64.so.1`
- `libstdc++.so.6` (required by greenlet; device `.0.22`)
- `libz.so.1` (required by Pillow's extension)
- `libsodium.so.18` (libnacl sign/verify; device 1.0.11)

Everything in Python/site-packages is private. Optional next step: bundle tested private copies of libsodium (newer than 1.0.11), libstdc++, and libz under `runtime/lib` with explicit loader paths, making upgrades independent of system libraries. That was not done in Phase 0C-2. Because the device glibc is 2.23, any private libraries must continue to be built with a glibc ≤2.17 ABI baseline (or otherwise verified against glibc 2.23).

## 5. Upgrade, backup and recovery impact

- **Independent upgrades:** each release is a complete directory; platform administrators can build/test offline, checksum it, copy it to UDISK, and switch `current`. No on-device compiler is needed.
- **Version pinning:** Python 3.12.16, Klipper v0.14.0, Moonraker v0.11.0 and all distributions are pinned in [klipper-lock.txt](../artifacts/phase0c2/proto/reports/klipper-lock.txt) and [moonraker-lock.txt](../artifacts/phase0c2/proto/reports/moonraker-lock.txt); input tarballs have SHA256s in [SHA256SUMS-inputs.txt](../artifacts/phase0c2/SHA256SUMS-inputs.txt).
- **Backup:** retain the compressed 71 MiB bundle plus pin data offline; a full runtime restore needs only the bundle, the device's system glibc/libstdc++/libz/libsodium (or the optional private libs), and configuration.
- **Factory reset:** the stock recovery path can erase the UDISK partition (Phase 0C-1 evidence). A runtime installed there is not automatically preserved. Future work must either reinstall it after recovery, store an offline copy, or extend recovery without breaking vendor guarantees.
- **Duplicate services:** running modern and vendor Klipper/Moonraker simultaneously requires distinct UDS/ports and duplicate memory; the prototype used isolated test harnesses (different containers/hosts) and did not attempt a same-device port cutover.

## 6. Resource verdict

- **Storage:** GO. 247 MiB extracted / 71 MiB compressed fits comfortably in the 5.7 GiB UDISK. Do not use the 261 MiB overlay.
- **Memory:** CONDITIONAL GO. Approx. 209 MiB measured under qemu wrapper; 1.476 GiB available baseline leaving likely >1 GiB; no swap and no kernel memcg require physical load testing.
- **CPU/timing:** CONDITIONAL GO. Functional WebSocket/event-loop tests passed, but no representative R818 real-time benchmark; clock_getres risk must be validated on hardware.
- **Recovery/maintenance:** CONDITIONAL GO. Versioned layout and rollback are straightforward; factory-reset behavior and same-device service cutover remain to be designed and tested.
