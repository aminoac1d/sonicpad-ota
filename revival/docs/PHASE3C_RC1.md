# Phase 3C — real SonicPad runtime integration and RC1 assembly

> RC1 artifacts and this report are preserved. The hardened successor is
> [PHASE3D_RC2.md](PHASE3D_RC2.md), which starts from this RC1 commit
> `63f7d4cd19b92313b50c8f0af0bff423233b466c`.

Phase 3C replaces the vendor Klipper/Moonraker Python trees inside the official
Creality 1.0.6.54.20 rootfs with one versioned runtime release, keeps the
original Qt shell, Fluidd Pad, Django backend, printer configuration and
calibration layout, and produces an offline USB SWU candidate. It does not
install, flash, reboot or otherwise modify a physical SonicPad.

## What changed

- [phase3_release.py](../tools/phase3_release.py) stages the real C3 runtime,
  injects Klipper/Moonraker version metadata, adds the stock CORS header
  allowance, restores the Creality Moonraker path mapping, and ships the stock
  timelapse component. The release manifest records every tracked file.
- [phase3_runtime_manager.py](../tools/phase3_runtime_manager.py) implements
  first-boot seeding, archive installation, activate/commit/rollback, recovery
  and status using the preserved vendor Python 3.7. `activate --force` is
  required while Moonraker reports an active or paused print when reachable.
- [health_supervisor.py](../tools/phase3_assets/usr/lib/sonicpad/health_supervisor.py)
  runs under vendor Python and commits a trial only after consecutive healthy
  samples. A failed trial restores the previous release and calls the
  controlled restart script. It also verifies that live processes are using the
  active release Python and, for a trial, that they started after the trial
  timestamp, preventing an old healthy service from falsely committing a new
  release. Sampling uses monotonic deadlines and records min/mean/max cadence in
  `state/health.json`.
- New procd services: `sonicpad-runtime` (S54, synchronous seed/recovery),
  `sonicpad-builder` and `sonicpad-routing-proxy` (S56), and
  `sonicpad-health` (S57). The stock Klipper/Moonraker services remain at S55,
  retargeted to `/mnt/UDISK/sonicpad/current` with the private runtime env.
- [phase3_rootfs.py](../tools/phase3_rootfs.py) starts from the official
  1.0.6.54.20 extraction, removes the vendor Python Klipper/Moonraker trees,
  preserves the vendor Klipper example-config/doc compatibility directories,
  installs the seed archive and service assets, retargets nginx, and builds
  the SquashFS.
- [phase3_swu.py](../tools/phase3_swu.py) retains the official kernel and
  U-Boot images unchanged, builds the cpio CRC SWU, generates `config.ini`
  through the stock Creality secret plugin, and validates the result with the
  stock `swupdate --check`.
- [phase3_lab.py](../tools/phase3_lab.py) runs the real integrated stack inside
  a disposable rootfs chroot. Klipper's MCU protocol dictionaries simulate the
  printer MCU; Klipper, Moonraker, the builder, the routing proxy, Django and
  nginx are real processes.
- [phase3_build_rc1.py](../tools/phase3_build_rc1.py) is a one-command
  orchestration wrapper for release staging/packing, rootfs construction and
  SWU validation.

## Reproduce

The private C3 runtime archive, pinned builder tree and official 1.0.6.54.20
extraction are prerequisites. Run from a Linux filesystem with root for the
chroot checks.

```sh
python3 revival/tools/phase3_build_rc1.py \
  --runtime /path/to/runtime-bundle-c3.tar.gz \
  --official-rootfs /root/phase2/official-1.0.6.54.20 \
  --official-swu-dir /path/to/extract-1.0.6.54.20/swu \
  --work /root/phase3c-build/rebuild \
  --version rc1 --swu-version 1.0.6.54.21
```

The individual commands used for this candidate were:

```sh
# stage and pack the runtime release
python3 - <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "revival/tools")
import phase3_release as rel
root = Path("/root/phase3c-lab-final")
rel.stage(root, "rc1", Path(".../runtime-bundle-c3.tar.gz"),
          Path("revival/mcu_builder"), rel.pins())
print(rel.pack_release(root, "rc1", Path("/root/phase3c-lab-final/release-rc1.tar.gz")))
PY

# build rootfs and SquashFS
python3 revival/tools/phase3_rootfs.py \
  --official-rootfs /path/to/official-1.0.6.54.20 \
  --release-archive /root/phase3c-lab-final/release-rc1.tar.gz \
  --tree /root/phase3c-build/rootfs-rc1-final \
  --squashfs /root/phase3c-build/rc1-final.sqsh \
  --manifest /root/phase3c-build/rc1-final-rootfs-manifest.json

# build and stock-validate the offline USB candidate
python3 revival/tools/phase3_swu.py \
  --rootfs-sqsh /root/phase3c-build/rc1-final.sqsh \
  --official-swu-dir /path/to/extract-1.0.6.54.20/swu \
  --official-rootfs /root/phase2/official-1.0.6.54.20 \
  --out-dir /root/phase3c-build/swu-final \
  --manifest /root/phase3c-build/swu-final-manifest.json
```

For the integrated lab on a disposable copy of the final rootfs:

```sh
unsquashfs -d /root/phase3c-build/final-extract /root/phase3c-build/rc1-final.sqsh
# inside a chroot with /proc, /dev/pts and an empty /mnt/UDISK:
/usr/bin/python3.7 /usr/lib/sonicpad/phase3_runtime_manager.py seed \
  --root /mnt/UDISK/sonicpad --version rc1 \
  --archive /usr/share/sonicpad-runtime/sonicpad-release-rc1.tar.gz
```

## RC1 artifacts (private, not committed)

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| Runtime seed `release-rc1.tar.gz` | 102,866,559 | `2cefe278cd8780377e9b7b0b4321b8e3f22a670f0aa20fec770f7a74ae85a4a8` |
| Rootfs `rc1-final.sqsh` | 489,566,208 | `e5b81e6a7da5a52350606572a21859e58559b809cfe72b0345564e70eac1cb2b` |
| SWU `t800-sonic_lcd-ab_1.0.6.54.21.swu` | 501,555,712 | `f2d6eb3be4e25a4b8ed3d9d1f1fc1f1da5b61e9c8e454088378fe3929e1ac520` |
| `config.ini` | 195 | `b04324e86460bf95f3f1048f3ff27a004853efdede9257ef1d35c6c47c2f5371` |

The SquashFS is 466.9 MiB against the 512 MiB partition limit, with
47,304,704 bytes (45.1 MiB) headroom. The official kernel and U-Boot payloads
are unchanged: kernel `f2c44754…54f9` (10,969,088 bytes), U-Boot `75cafea0…4b8e`
(1,015,808 bytes). `config.ini` decrypts through the stock secret plugin to
`whole_machine` metadata for SWU MD5 `cfc49be9d87e0e9c30cae604e8114667`, file
`t800-sonic_lcd-ab_1.0.6.54.21.swu`, version `20261222000026`.

## Runtime and service integration

The seed archive contains the complete C3 Python 3.12 runtime, Klipper
v0.14.0+c9559fa, Moonraker v0.11.0+985c1d0, the pinned MCU builder, and the
complete 28,161,421-byte Klipper build source archive. The device layout is:

- `/mnt/UDISK/sonicpad/releases/<version>` — immutable release trees.
- `/mnt/UDISK/sonicpad/current` / `previous` — tested `current` and rollback pointer.
- `/mnt/UDISK/sonicpad/.phase3-trial` — pending health trial marker.
- `/mnt/UDISK/sonicpad/.phase3-pending` — interrupted pointer journal.
- `/mnt/UDISK/sonicpad/state/health.json` — health cadence and trial state.

`runtime_boot.sh` runs synchronously at S54 before Klipper/Moonraker. It
verifies the seed checksum, installs the release if needed, verifies the
release manifest, and repairs a corrupt seed from the original rootfs copy. It
also creates the stock Creality data directories without overwriting printer
configs or calibration files. A seed trial marker is deliberately not created
for the first release; later activations use a health trial.

On a healthy trial `health_supervisor.py` commits after three consecutive
healthy samples (production interval 5 s). A failed trial restores the previous
release and calls `/usr/lib/sonicpad/restart_runtime.sh`. `sonicpad-release`
supports `seed`, `install`, `verify`, `activate`, `commit`, `rollback`,
`recover` and `status`; `activate` and `rollback` restart the printing
services after changing the release pointer.

The stock Moonraker/Moonraker paths are restored to the Creality layout:
`printer_config[2-4]`, `printer_logs[2-4]`,
`/mnt/UDISK/.crealityprint/{upload,video,snapshot}`, and the vendor Klipper
example-config/doc directories. Default Moonraker configs remove the stale
Fluidd update-manager client and disable Moonraker system updates so a fresh
install does not emit OpenWrt provider errors. Existing user `moonraker.conf`
files are not overwritten by the integration. The stock `[timelapse]`
component from the official rootfs is included and loads under the modern
Moonraker without warnings; the actual camera/ffmpeg path remains a hardware
feature and is not exercised here.

Nginx routes `/settings` on ports 80 and 8000 to the routing proxy (8005),
`/settings/printer/bin` and `/api/feedback/update_klipper_bin` to the local
builder (8070), forwards the browser Host header, and leaves `/files` and the
Django backend at 8004. The proxy rewrites the original `get_server_url`
response to the local same-origin builder and preserves every other response
field.

## Validation summary

- Phase 3A/3B unit tests: **23 tests passed** (`test_phase3*.py`), including
  manifest integrity, CORS/version metadata, Moonraker compatibility patching,
  archive installation, activation, commit and rollback.
- Phase 2B routing proxy: **5 tests passed**, including dynamic Host rewrite to
  `http://sonicpad.test`.
- Real C3 staging and ARM64 smoke: the real seed and real C3 Python/Klipper/
  Moonraker/builder/proxy passed the Phase 3B smoke in the ARM64 chroot.
- Final integrated lab (disposable final RC1 rootfs, real processes):
  Klipper `v0.14.0+c9559fa`, Moonraker `v0.11.0+985c1d0`, real stock Ender-3
  S1 Plus config with Klipper debug dictionaries, `display_status`,
  `pause_resume`, `virtual_sdcard`, CORS `CXSW-OS-LANG`, stock Django
  `get_server_url`, nginx static page, STM32F401 async build/export
  (`klipper.bin`, 36,444 bytes, hash-verified) and AVR non-STM32 sync
  build/export (`klipper.elf.hex`, 126,185 bytes, hash-verified).
- Release lifecycle under vendor Python 3.7: install rc2, activate, commit,
  activate rc1, trial rollback, and health trial commit were verified using
  real release archives and real services. A health trial with unavailable
  services rolled back from `rcbad` to the previous release.
- Final SquashFS extraction through `unsquashfs` and a clean UDISK boot seed
  both passed. The final SWU passed the stock `swupdate --check` and the stock
  secret plugin round-trip for `config.ini`.

Sanitized evidence is stored in [revival/artifacts/phase3c](../artifacts/phase3c/README.md);
private images and SWU/config files remain outside the repository under
`artifacts/phase3c/private/` on the build machine.

## Compatibility matrix

| Original feature | Status | Evidence / limit |
|---|---|---|
| Fluidd Pad web assets | Verified offline | Real nginx served port 8000, HTTP 200; browser/Qt interaction not exercised. |
| Qt browser shell | Untested | Original files preserved; not launched in chroot. |
| Django backend | Verified offline | Real vendor venv served `get_server_url` and `get_printer_model_list`; hardware-dependent endpoints returned stock errors without hardware. |
| Nginx routing | Verified offline | `nginx -t` passed; real `/settings` proxy and builder routes used by the integrated lab. |
| Klipper printing host | Verified with simulated MCU | Real v0.14.0+c9559fa parsed the stock Ender-3 S1 Plus config and exposed display/pause/virtual-sdcard objects using F401 and host-MCU dictionaries. |
| Moonraker service | Verified offline | Real v0.11.0+985c1d0, CORS custom header, stock path mapping, timelapse component loaded; primary instance tested, instances 2–4 remain untested. |
| Local MCU builder, STM32 | Verified offline | Real F401 async `/settings/printer/bin` build and export through nginx; hash matches. No flashing. |
| Local MCU builder, non-STM32 | Verified offline | Real AVR sync `/api/feedback/update_klipper_bin` build and export through nginx; hash matches. No flashing. |
| Original Generate/Export UI actions | API-verified; UI untested | Nginx/builder contracts verified end-to-end; actual Qt button flow and physical USB export not run. |
| Printer configs and calibration | Preserved | Stock configs and data paths kept; no user config or calibration data modified; physical printer validation absent. |
| Runtime updates and rollback | Verified offline | Real rc1/rc2 install/activate/commit/rollback under vendor Python and health trial commit/rollback; cold-boot procd handoff not exercised. |
| procd startup/restart services | Implemented; partial verification | Scripts installed at S54–S57 and command environments verified; full OpenWrt procd boot/restart was not run in the chroot. |
| Factory reset recovery | Verified in disposable rootfs | Wiped UDISK + seed extraction from extracted SquashFS and re-verification passed; physical factory reset untested. |
| USB SWU candidate/config.ini | Verified offline | Stock `swupdate --check`, stock secret encrypt/decrypt round trip, cpio CRC, MD5 matches; no physical USB install. |
| Stock Moonraker LMDB print history | Degraded / not migrated | Modern Moonraker uses `/mnt/UDISK/database`; existing `/mnt/UDISK/.moonraker_database*` data migration was not implemented or validated. |
| Existing custom Moonraker config | Degraded | User configs are preserved; an existing `[update_manager client fluidd]` section may still log a non-fatal warning. |
| Timelapse | Component verified; hardware untested | Stock component loads; camera/ffmpeg rendering and UI end-to-end were not run. |
| Multi-printer instances 2–4 | Implemented; untested | Server scripts and path mapping patched; only primary instance was exercised. |
| Webcam/cloud/network hardware integrations | Untested | Original vendor files preserved; no physical network, camera or peripheral validation. |

## Limits and remaining work

This is an **offline RC1 candidate**, not a public firmware release. No physical
SonicPad was contacted, no printer MCU was connected or flashed, no USB/SWU was
installed, no partition was written, and no live service was cut over.

Remaining validation before physical deployment:

1. Boot the image on a disposable device (or emulator with the stock
   bootloader/A-B flow), observe rc.d ordering, procd respawn, UDISK first-boot
   extraction, Moonraker/Klipper ready state, and a clean health trial commit.
2. Validate the stock USB upgrade path and `config.ini` acceptance by the
   original UI, including A/B slot selection, version metadata, and rollback
   after an interrupted installation.
3. Exercise printer-specific configs and calibration on real hardware, including
   MCU serial, host MCU, ADXL/input shaper, fans, bed mesh, timelapse and camera
   paths.
4. Decide whether to migrate stock Moonraker LMDB history to
   `/mnt/UDISK/database`; this is not part of the offline candidate.
5. Exercise a real failed-runtime trial (for example a broken Moonraker
   component) through procd, not only a no-service health trial.
6. Exercise the four printer/Moonraker/Klipper instances together, including
   their distinct UDS and config/log directories.
