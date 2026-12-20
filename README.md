# SonicPad Custom Firmware Builder

> **Preservation branch notice:** The accepted Candidate A architecture and the
> current preservation/recovery work are documented in
> [`revival/README.md`](revival/README.md). Phase 1 adds the read-only device
> backup map, encrypted-backup verification, official recovery resources and the
> legacy/printer integration plans. Phase 2 audits the original printer
> firmware-generation workflow and prototypes an offline Klipper v0.14.0 MCU
> builder; Phase 2B implements it and demonstrates the original-UI Generate/Export
> flow against the local builder. Phase 2C hardens identity/eligibility,
> prepares target-equivalent ARM64 and measures a combined rootfs prototype.
> No firmware release, restore or flash has occurred. The legacy builder notes
> below are retained for reference.

Build a PhoenixSuit-flashable `.img` for the Creality SonicPad with latest Klipper, Moonraker, Fluidd, Mainsail — and Creality OTA blocked.

## Features

- **Latest Klipper/Moonraker** — upstream versions, not Creality's stale fork
- **Pre-baked pip packages** — 84 packages installed, zero pip recovery on boot
- **c_helper.so pre-compiled** — no `gcc` needed, no rebuild attempt at boot
- **Clean git repos** — `core.filemode=false`, `skip-worktree` on lib/ and patches
- **OTA-safe** — init script re-patches `__init__.py` after any `git pull` overwrites it
- **Creality OTA blocked** — DNS-level block via `/etc/hosts` + `nsswitch.conf`
- **Stock UI preserved** — CrealityPrint Django/Qt stack untouched
- **Automatic fixes** — boot scripts handle dirty repos, double-nested `.git`, timestamps

## Files

```
sonicpad-custom-firmware/
├── README.md
├── CONTEXT.md                    # Full build context, decisions, history
├── rebuild_final.sh              # Main build script (SquashFS + imagewty repack)
├── rootfs_overlay/
│   └── etc/
│       ├── hosts                 # Creality OTA DNS block
│       ├── nsswitch.conf         # Required for /etc/hosts to work on this glibc
│       └── init.d/
│           ├── klipper_service   # Patched Klipper boot script
│           └── moonraker_service # Patched Moonraker boot script
├── patches/
│   └── __init__.py.diff          # Skip c_helper.so gcc build (no gcc on device)
├── scripts/
│   ├── fix_c_helper.py           # Touch c_helper.so on live device
│   ├── fix_git_and_restart.py    # Git cleanup + service restart
│   ├── unshallow_klipper.py      # Fetch full git history
│   └── sync_fixes.py             # Pull device state into overlay source
└── tools/                        # imagewty-tool goes here (clone at build time)
```

## Prerequisites

- WSL2 with Ubuntu (or any Linux environment)
- Stock Creality `.img` (e.g. `t800-sonic_lcd_uart0-1.0.6.43.51.img`)
- `rootfs_extracted/` — the unpacked root filesystem from the stock `.img`

## Build Process

1. **Prepare rootfs_extracted** — clone Klipper into `usr/share/klipper/`, Moonraker into `usr/share/moonraker/`, install pip packages
2. **Apply overlay** — `cp -r rootfs_overlay/* rootfs_extracted/`
3. **Apply patches** — `patch -p1 < patches/__init__.py.diff`
4. **Run build** — `./rebuild_final.sh`
5. **Flash** — use PhoenixSuit to flash the output `.img`

## Key Technical Decisions

See `CONTEXT.md` for the full history, root causes, and design rationale behind every fix.

### Why not update OpenWrt?

The SonicPad runs Creality's custom OpenWrt for the Allwinner R818 SoC. No public BSP exists — the LCD, touch, WiFi, and GPU drivers are proprietary and tied to kernel 4.9. A full OS upgrade would require months of reverse-engineering with high brick risk. Instead, we fix individual components (Python, git, packages) within the existing OS.

### Why patch __init__.py instead of fixing timestamps?

The CRLF fix (`sed -i`) in the build script touches all C source files, making them newer than `c_helper.so`. On the device, overlayfs copy-up behavior is unreliable for `touch`. Patching `__init__.py` to skip the build check is the definitive fix — no timestamp dependency.

### Why is nsswitch.conf needed?

This glibc build ignores `/etc/hosts` without `nsswitch.conf` containing `hosts: files dns`. Without it, DNS block entries in `/etc/hosts` have no effect.

## License

The build scripts and patches in this repository are provided under the MIT License. The resulting `.img` contains third-party software (Klipper GPLv3, Moonraker GPLv3, Fluidd GPLv3, Mainsail GPLv3, OpenWrt GPL) and proprietary Creality components. Redistribution of the `.img` may carry additional restrictions.
