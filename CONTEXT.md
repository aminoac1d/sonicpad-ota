# SonicPad Custom Firmware — Build Context

## Goal

Build a permanently functional custom SonicPad firmware with latest Klipper/Moonraker/Fluidd/Mainsail, dead Creality OTA, error-free update buttons, packaged as a PhoenixSuit-flashable `.img` that boots and works on any stock SonicPad.

## Constraints

- Creality UI (CrealityPrint Django/Qt stack) must stay 100% intact
- A/B boot safety (swupdate, rootfsA/B, bootA/B partitions) preserved
- PhoenixSuit `.img` is the primary delivery method
- Stock swupdate v2019.11.0 expects non-standard 110-byte CPIO header — standard 94-byte headers cause "CPIO Header corrupted"
- `imagewty-tool` handles all `.img` repacking including encrypted V-file checksum recalculation
- SquashFS must use gzip compression with 256KB block size — matches stock exactly
- Config.ini must be AES-ECB 195 bytes matching stock format
- c_helper.so must be compiled against GLIBC_2.17 only (link against stock libpthread-2.23.so)
- Device has SQLite 3.12.2 (no ON CONFLICT) — but Moonraker v0.10.0+ uses INSERT OR REPLACE; no patch needed
- All Moonraker pip packages must be pre-installed in SquashFS to prevent `try_pip_recovery()` on every boot
- Both Klipper and Moonraker repos must be CLEAN (`is_dirty: False`) for green update buttons
- No internet required for boot — packages baked in
- No `gcc` on device — `c_helper.so` must be pre-compiled

## How Each Problem Was Solved

### 1. Klippy Won't Start (c_helper.so rebuild fails)

**Root cause:** Klippy's `klippy/chelper/__init__.py` checks if C source files are newer than `c_helper.so`. If so, it runs `gcc` to rebuild — but there's no `gcc` on device.

**Timing issue:** The CRLF fix in the build script (`sed -i` on `.c`, `.h`, `.py` files) rewrites all sources with fresh timestamps, making them newer than the pre-compiled `.so`.

**Why touch in init script failed:** On overlayfs (SquashFS + writable overlay), `touch` on a SquashFS file triggers copy-up, but the behavior is inconsistent. The base `.img` had no touch fix.

**Fix (rebuild_final.sh):** Touch `c_helper.so` AFTER the CRLF fix in the build script.

**Fix (klipper_service):** Remove overlay whiteout, then touch to expose SquashFS version with correct mtime.

**Definitive fix (__init__.py patch):** Remove the entire build code path. `check_build_c_library()` just returns the path to the pre-compiled `.so`. No timestamp check, no gcc invocation.

**OTA survival:** The init script includes a base64-encoded Python re-patch that runs on every boot. If `git pull` overwrites `__init__.py` with upstream, the next boot re-patches it.

### 2. Git Repos Dirty (2278 files modified)

**Root cause 1:** CRLF in working tree from Windows extraction. Files extracted from the `.img` had DOS line endings, causing git to see every file as modified.

**Fix:** `git checkout --force` with LF-only git config.

**Root cause 2:** Windows DrvFs sets +x on all files. Git sees 644→755 permission changes on all files.

**Fix:** `git config core.filemode false` in both repos, applied on every boot via init scripts.

**Root cause 3:** Klipper `lib/` (205MB of MCU headers) excluded from SquashFS but tracked by git. Missing files show as deleted.

**Fix:** `git update-index --skip-worktree` on all files in `lib/`, applied on every boot. Also excluded from SquashFS via `mksquashfs -ef`.

### 3. Moonraker .git Double-Nested

**Root cause:** Windows tar extraction creates `.git/.git/` instead of `.git/`.

**Fix:** Init script checks for `.git/.git` and corrects it on every boot.

### 4. Klipper Version Shows v0.0.0-7 (shallow clone)

**Root cause:** Stock firmware uses a shallow clone (7 commits). `git describe --tags` can't find any tags.

**Fix:** `git fetch --unshallow origin` gives full history (6256 commits). Version now shows `v0.13.0-656-g4cc47cf5`.

### 5. Moonraker Shows INVALID for Update

**Root cause:** `pinned_commit` was set in moonraker.conf, which prevents `git fetch` from checking for updates.

**Fix:** Remove `pinned_commit` from moonraker.conf. Both repos now show `is_valid: True`.

### 6. Moonraker Shows Method Not Found (printer.info)

**Root cause:** Klippy not running (c_helper.so build failure cascades). Moonraker can't connect to Klippy's UDS socket.

**Fix:** Same as #1 — once Klippy runs, Moonraker connects fine.

### 7. Creality OTA Update Shows in UI

**Root cause:** `/etc/hosts` entries were ignored because `nsswitch.conf` was missing. glibc on this device requires explicit `hosts: files dns` to consult `/etc/hosts`.

**Fix:** Create `/etc/nsswitch.conf` with `hosts: files dns`. Also update `config.yaml` on UDISK to change `upgrade_domain` to `http://0.0.0.0`.

**Note:** The DNS block only affects local resolution. Nslookup queries DNS directly and will still return real IPs, but application-layer resolution via `getaddrinfo()` respects `/etc/hosts`.

### 8. SquashFS Too Large (xz compression fails)

**Root cause:** Stock expects gzip compression at 256KB block size. xz compression at 128KB produces a slightly larger image that doesn't boot (device hangs at Creality logo).

**Fix:** Always use `mksquashfs ... -comp gzip -b 262144`. Must match stock exactly.

### 9. c_helper.so 0 Bytes (overlay whiteout bug)

**Root cause:** Init script had `rm -f c_helper.so` followed by `touch c_helper.so`. `rm -f` on a SquashFS file adds an overlay whiteout. `touch` then creates a NEW 0-byte file instead of copy-up of the SquashFS version.

**Fix:** Remove the `rm -f` line. Just `touch` triggers a proper overlayfs copy-up (copies full SquashFS content + updates mtime).

## What's In the .img

- Klipper upstream `v0.13.0-656-g4cc47cf5`
- Moonraker upstream `v0.10.0-20-g90084858`
- Fluidd `v1.37.0`
- Mainsail `v2.17.0`
- 84 pip packages in moonraker-env
- Patched `__init__.py` (no gcc build)
- `/etc/hosts` — Creality OTA blocked
- `/etc/nsswitch.conf` — `hosts: files dns`
- Init scripts with auto-fix for git, c_helper.so, and OTA re-patch
- SquashFS 415MB (fits in 446MB partition)
- .img 879MB (921MB on disk)

## What's NOT Changed

- CrealityPrint Django app (compiled `.so` files)
- Qt5 QML touchscreen UI
- Kernel, bootloader, drivers
- Partition layout, A/B boot
- Stock swupdate mechanism

## Device Info

- **IP:** 192.168.100.105
- **SSH:** root / cxsw-sonic_2023
- **CPU:** Allwinner R818 (4x ARMv8)
- **Kernel:** 4.9.191
- **glibc:** 2.23
- **Python:** 3.7.8 (system), klippy-env/moonraker-env (virtualenvs)
- **Storage:** PhoenixSuit .img with rootfsA/B on NAND, UDISK on SD/emmc
