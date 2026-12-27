#!/usr/bin/env python3
"""Phase 3F BootGuide v0.14 asset generation pipeline (offline only).

Reads the sanitized 50-model BootGuide catalog, builds the minimal set of
unique pinned-Klipper v0.14.0 MCU targets, stages version-matched assets at
the exact original vendor paths, and emits a manifest that the runtime
BootGuide copy guard and direct-flash dispatcher use to allow only generated
assets and reject unsupported/ambiguous/stale sources explicitly.

No physical device, USB, printer or bootloader is touched. Built binaries stay
outside the repository under --work; only hashes/sizes and sanitized metadata
go into --stage/bootguide-manifest.json and the public evidence artifact.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO))
from mcu_builder.core import Builder  # noqa: E402

FW_ROOT = "/usr/share/klipper-brain/printer_config/firmware"
QUARANTINE_ROOT = "/usr/share/klipper-brain/legacy-mcu-quarantine/firmware"
SOURCE_SHA = "ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03"
SOURCE_VERSION = "v0.14.0"
SOURCE_COMMIT = "c9559fa04ec6b11fb1a9a1610903546319fcf310"
KCONFIG_OFF = "# CONFIG_LOW_LEVEL_OPTIONS is not set\n"
VENDOR_ROOT = Path("/root/phase3e-build/final-extract")
VENDOR_ARM_BIN = VENDOR_ROOT / "usr/share/gcc-arm-none-eabi/bin"
VENDOR_AVR_BIN = VENDOR_ROOT / "usr/share/avr-gcc/bin"

# Upstream Klipper v0.14.0 supports the STM32F103 64KiB bootloader: Kconfig
# STM32_FLASH_START_10000 is enabled for MACH_STM32F1 (which includes
# MACH_STM32F103), and src/generic/armcm_link.lds.S uses FLASH_SIZE=0x10000 as
# the application-region LENGTH at 0x8010000.  Earlier builder code mistook
# FLASH_SIZE for total physical flash (limit=FLASH_SIZE-offset => 0) and wrongly
# blocked the two stock CR-10 Smart/Pro F103 rows.  The builder now models the
# 64KiB application region and the 512KiB physical STM32F103xE capacity
# separately; f103_64k_usart1_pa0 is built and offline-validated.
BLOCKED_TARGETS = {}

TARGETS = {
    "f103_28k_usart1_gd32safe": {
        "profile": "STM32F103",
        "config": """CONFIG_LOW_LEVEL_OPTIONS=y
CONFIG_MACH_STM32=y
CONFIG_MACH_STM32F103=y
CONFIG_STM32F103GD_DISABLE_SWD=y
CONFIG_BOARD_DIRECTORY="stm32"
CONFIG_MCU="stm32f103xe"
CONFIG_STM32_FLASH_START_7000=y
CONFIG_STM32_CLOCK_REF_8M=y
CONFIG_STM32_SERIAL_USART1=y
CONFIG_SERIAL_BAUD=250000
""",
        "evidence": "Stock configs: STM32F103, 28KiB bootloader, USART1 PA10/PA9. Ender-3 Neo/Pro V4.2.2 configs also warn 2022 boards may carry GD32F103, so this shared build disables SWD at startup (no affected config uses PA13/PA14) and covers both documented chips.",
    },
    "f103_64k_usart1_pa0": {
        "profile": "STM32F103",
        "config": """CONFIG_LOW_LEVEL_OPTIONS=y
CONFIG_MACH_STM32=y
CONFIG_MACH_STM32F103=y
CONFIG_BOARD_DIRECTORY="stm32"
CONFIG_MCU="stm32f103xe"
CONFIG_STM32_FLASH_START_10000=y
CONFIG_STM32_CLOCK_REF_8M=y
CONFIG_STM32_SERIAL_USART1=y
CONFIG_SERIAL_BAUD=250000
CONFIG_INITIAL_PINS="PA0"
""",
        "evidence": "Upstream Klipper v0.14 supports STM32F103 64KiB bootloader (commit 91a27ef; Kconfig STM32_FLASH_START_10000 + MACH_STM32F1); stock CR-10 Smart/Pro CR-FDM-v2.5.S1 configs explicitly request STM32F103, 64KiB bootloader, USART1, 250000; Pro requires PA0 high. Klipper's generic linker gives a 64KiB application region at 0x8010000; the 34,784-byte image fits; physical STM32F103xE flash is 512KiB. Offline build only; physical host/MCU validation not run.",
    },
    "f401_64k_usart1": {
        "profile": "STM32F401",
        "config": KCONFIG_OFF + """CONFIG_MACH_STM32=y
CONFIG_MACH_STM32F401=y
CONFIG_BOARD_DIRECTORY="stm32"
CONFIG_MCU="stm32f401xc"
CONFIG_STM32_FLASH_START_10000=y
CONFIG_STM32_SERIAL_USART1=y
CONFIG_SERIAL_BAUD=250000
""",
        "evidence": "Stock configs: STM32F401, 64KiB bootloader, USART1 PA10/PA9; Ender-3 S1 Plus F401 HSE is 8MHz (Phase 2D board evidence). Kconfig default 8MHz selected with low-level options off.",
    },
    "f401_64k_usart1_pa0": {
        "profile": "STM32F401",
        "config": """CONFIG_LOW_LEVEL_OPTIONS=y
CONFIG_MACH_STM32=y
CONFIG_MACH_STM32F401=y
CONFIG_BOARD_DIRECTORY="stm32"
CONFIG_MCU="stm32f401xc"
CONFIG_STM32_FLASH_START_10000=y
CONFIG_STM32_CLOCK_REF_8M=y
CONFIG_STM32_SERIAL_USART1=y
CONFIG_SERIAL_BAUD=250000
CONFIG_INITIAL_PINS="PA0"
""",
        "evidence": "CR-10 Smart/Pro CR-FDM-v2.5.S1 configs: STM32F401, 64KiB bootloader, USART1; Pro requires PA0 high at startup. Shared vendor path uses the Pro-required PA0 build; standard Smart config does not use PA0.",
    },
    "f103_28k_usart3_q5": {
        "profile": "STM32F103",
        "config": """CONFIG_LOW_LEVEL_OPTIONS=y
CONFIG_MACH_STM32=y
CONFIG_MACH_STM32F103=y
CONFIG_BOARD_DIRECTORY="stm32"
CONFIG_MCU="stm32f103xe"
CONFIG_STM32_FLASH_START_7000=y
CONFIG_STM32_CLOCK_REF_8M=y
CONFIG_STM32_SERIAL_USART3=y
CONFIG_SERIAL_BAUD=250000
""",
        "evidence": "Stock/upstream Flsun Q5 config: STM32F103, 28KiB bootloader, USART3 PB11/PB10; pin script update_mks_robin.py XOR packaging to Robin_nano.bin.",
    },
    "f407_32k_usart3_q5": {
        "profile": "STM32F407",
        "config": """CONFIG_LOW_LEVEL_OPTIONS=y
CONFIG_MACH_STM32=y
CONFIG_MACH_STM32F407=y
CONFIG_BOARD_DIRECTORY="stm32"
CONFIG_MCU="stm32f407xx"
CONFIG_STM32_FLASH_START_8000=y
CONFIG_STM32_CLOCK_REF_8M=y
CONFIG_STM32_SERIAL_USART3=y
CONFIG_SERIAL_BAUD=250000
CONFIG_INITIAL_PINS="!PC6,!PD13"
""",
        "evidence": "Stock Q5 config: 'if chip is STM32F407 direct rename klipper.bin to Robin_nano35.bin'. Legacy vector reset 0x08008289 implies 32KiB application base. Klipper community report for MKS Robin Nano V1.3/3.5 STM32F407 specifies 32KiB bootloader, 8MHz, USART3, initial pins !PC6,!PD13 (community evidence, not vendor-validated).",
    },
    "f407_48k_usb_sr": {
        "profile": "STM32F407",
        "config": KCONFIG_OFF + """CONFIG_MACH_STM32=y
CONFIG_MACH_STM32F407=y
CONFIG_BOARD_DIRECTORY="stm32"
CONFIG_MCU="stm32f407xx"
CONFIG_STM32_FLASH_START_C000=y
CONFIG_STM32_USB_PA11_PA12=y
""",
        "evidence": "Stock Flsun SR config: STM32F407, 48KiB bootloader, 8MHz, USB PA11/PA12; output Robin_nano_v3.bin. Legacy vector reset 0x0800c1f9 confirms 48KiB application base. The directory's other legacy firmware.bin is not generated (early SKR variant unproven).",
    },
    "f407_128k512_usb_prusa": {
        "profile": "STM32F407",
        "config": KCONFIG_OFF + """CONFIG_MACH_STM32=y
CONFIG_MACH_STM32F407=y
CONFIG_BOARD_DIRECTORY="stm32"
CONFIG_MCU="stm32f407xx"
CONFIG_STM32_FLASH_START_20200=y
CONFIG_STM32_USB_PA11_PA12=y
""",
        "evidence": "Stock/upstream Prusa Mini config: STM32F407, 128KiB + 512 byte offset bootloader, USB communication; legacy vector reset 0x08020369 confirms 0x20200 base.",
    },
    "f401_64k_usart2_serial": {
        "profile": "STM32F401",
        "config": """CONFIG_LOW_LEVEL_OPTIONS=y
CONFIG_MACH_STM32=y
CONFIG_MACH_STM32F401=y
CONFIG_BOARD_DIRECTORY="stm32"
CONFIG_MCU="stm32f401xc"
CONFIG_STM32_FLASH_START_10000=y
CONFIG_STM32_CLOCK_REF_8M=y
CONFIG_STM32_SERIAL_USART2=y
CONFIG_SERIAL_BAUD=250000
""",
        "evidence": "Pinned upstream Ender-3 S1 config and stock Ender-3 S1 Plus config: direct serial connection uses USART2 PA3/PA2. Shared vendor serial_401 path is for S1/S1 Pro/S1 Plus (Ender-5 S1 shares it but its direct-serial wiring is not documented).",
    },
    "f103_28k_usart3_serial": {
        "profile": "STM32F103",
        "config": """CONFIG_LOW_LEVEL_OPTIONS=y
CONFIG_MACH_STM32=y
CONFIG_MACH_STM32F103=y
CONFIG_BOARD_DIRECTORY="stm32"
CONFIG_MCU="stm32f103xe"
CONFIG_STM32_FLASH_START_7000=y
CONFIG_STM32_CLOCK_REF_8M=y
CONFIG_STM32_SERIAL_USART3=y
CONFIG_SERIAL_BAUD=250000
""",
        "evidence": "Vendor firmware path serial/klipper_103_serial_usart3.bin (CR-6 SE/Max, Sermoon D1) names USART3; stock CR-6 configs document direct serial USART3.",
    },
    "avr_atmega1284p_uart0": {
        "profile": "AVR_atmega1284p",
        "config": KCONFIG_OFF + """CONFIG_MACH_AVR=y
CONFIG_AVR_SELECT=y
CONFIG_MACH_atmega1284p=y
CONFIG_BOARD_DIRECTORY="avr"
CONFIG_MCU="atmega1284p"
CONFIG_CLOCK_FREQ=16000000
CONFIG_AVR_SERIAL_UART0=y
CONFIG_SERIAL_PORT=0
CONFIG_SERIAL_BAUD=250000
""",
        "evidence": "Stock Ender-3 Pro/CR-10 AVR1284p configs: 16MHz ATmega1284p, avrdude serial programming at 57600 on ttyUSB; UART0/250000 Klipper serial.",
    },
    "avr_atmega2560_uart0": {
        "profile": "AVR_atmega2560",
        "config": KCONFIG_OFF + """CONFIG_MACH_AVR=y
CONFIG_AVR_SELECT=y
CONFIG_MACH_atmega2560=y
CONFIG_BOARD_DIRECTORY="avr"
CONFIG_MCU="atmega2560"
CONFIG_CLOCK_FREQ=16000000
CONFIG_AVR_SERIAL_UART0=y
CONFIG_SERIAL_PORT=0
CONFIG_SERIAL_BAUD=250000
""",
        "evidence": "Stock Ender-5 Plus/CR-10S/CR-10 V2/V3/S4/S5 and Prusa MK3S AVR2560 configs: 16MHz ATmega2560 Klipper board; UART0/250000 serial.",
    },
    "hc32f460_168m_pa7pa8": {
        "profile": "HC32F460",
        "config": """CONFIG_MACH_HC32F460=y
CONFIG_HC32F460_SERIAL_PA7_PA8=y
CONFIG_HC32F460_FLASH_APPLICATION_ADDRESS_0x008000=y
CONFIG_HC32F460_CLOCK_SPEED_168M=y
""",
        "evidence": "Pinned Klipper config/printer-creality-ender2pro-hc32-2022.cfg: HC32F460, serial PA7/PA8; stock Ender2Pro config repeats PA7/PA8. Vendor legacy HC32 vector (SP 0x20000000, reset 0x8071) confirms 0x8000 application base; Kconfig first/default clock choice 168MHz.",
    },
}

# target -> stage path(s) relative to the firmware root
OUTPUTS = {
    "f103_28k_usart1_gd32safe": [
        ("klipper_103_v02.bin", "klipper.bin"),
        ("klipper_103_28KBBootloader_CR10Smart_v02.bin", "klipper.bin"),
        ("klipper_ender7_103_v02.bin", "klipper.bin"),
    ],
    "f103_64k_usart1_pa0": [
        ("klipper_103_64KBBootloader_CR10Smart_v02.bin", "klipper.bin"),
        ("serial/klipper_103_64K_Bootloader_CR10Smart_serial.bin", "klipper.bin"),
    ],
    "f401_64k_usart1": [
        ("STM32F4_UPDATE/klipper_401_v02.bin", "klipper.bin"),
    ],
    "f401_64k_usart1_pa0": [
        ("STM32F4_UPDATE/klipper_401_64KBbootloader_CR10Smart_v02.bin", "klipper.bin"),
    ],
    "f407_128k512_usb_prusa": [
        ("klipper_407_prusamini_v02.bin", "klipper.bin"),
    ],
    "f401_64k_usart2_serial": [
        ("serial/STM32F4_UPDATE/klipper_serial_401.bin", "klipper.bin"),
    ],
    "f103_28k_usart3_serial": [
        ("serial/klipper_103_serial_usart3.bin", "klipper.bin"),
    ],
    "avr_atmega1284p_uart0": [
        ("klipper1284P_v02.elf.hex", "klipper.elf.hex"),
        ("serial/klipper1284P_serial.elf.hex", "klipper.elf.hex"),
    ],
    "avr_atmega2560_uart0": [
        ("klipper2560_v02.elf.hex", "klipper.elf.hex"),
        ("klipper_2560_prusamk3s_v02.elf.hex", "klipper.elf.hex"),
        ("serial/klipper2560_serial.elf.hex", "klipper.elf.hex"),
    ],
    "hc32f460_168m_pa7pa8": [
        ("user/klipper_huada_460_v02.bin", "klipper.bin"),
        ("serial/user/klipper_huada_460_serial.bin", "klipper.bin"),
    ],
}
# Targets whose output is post-processed rather than copied directly.
SPECIAL_OUTPUTS = {
    "f103_28k_usart3_q5": [("Q5-klipper/Robin_nano.bin", "mks_xor")],
    "f407_32k_usart3_q5": [("Q5-klipper/Robin_nano35.bin", "klipper.bin")],
    "f407_48k_usb_sr": [("SR-klipper/Robin_nano_v3.bin", "klipper.bin")],
}
DIRECTORY_ASSETS = {"Q5-klipper", "SR-klipper"}


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def mks_robin_xor(src):
    """Pinned Klipper scripts/update_mks_robin.py algorithm (no external tool)."""
    pattern = [0xA3, 0xBD, 0xAD, 0x0D, 0x41, 0x11, 0xBB, 0x8D, 0xDC, 0x80,
               0x2D, 0xD0, 0xD2, 0xC4, 0x9B, 0x1E, 0x26, 0xEB, 0xE3, 0x33,
               0x4A, 0x15, 0xE4, 0x0A, 0xB3, 0xB1, 0x3C, 0x93, 0xBB, 0xAF,
               0xF7, 0x3E]
    out = bytearray(src)
    for pos in range(320, min(31040, len(out))):
        out[pos] ^= pattern[pos & 31]
    return bytes(out)


def build_or_reuse(target_key, spec, work, args):
    config = spec["config"]
    # Build with the exact vendor cross-compilers shipped in the RC3 rootfs:
    # ARM Embedded GCC 6.3.1 (20170620) and AVR GCC 5.4.0. They are AArch64
    # executables; QEMU user-mode plus the rootfs sysroot runs them without a
    # chroot and keeps the generated assets comparable to Firmware Tools.
    is_avr = spec["profile"].startswith("AVR_")
    if is_avr:
        vendor_bin = VENDOR_AVR_BIN
    else:
        vendor_bin = VENDOR_ARM_BIN
    if not (vendor_bin / ("avr-gcc" if is_avr else "arm-none-eabi-gcc")).is_file():
        raise RuntimeError("vendor toolchain missing under %s" % VENDOR_ROOT)
    os.environ["QEMU_LD_PREFIX"] = str(VENDOR_ROOT)
    toolchain_paths = [vendor_bin, Path("/usr/bin")]
    bconf = {
        "source_archive": str(args.source_archive),
        "source_sha256": SOURCE_SHA,
        "workspace_root": str(work / "workspaces"),
        "output_root": str(work / "builds"),
        "logs_root": str(work / "logs"),
        "toolchain_paths": [str(p) for p in toolchain_paths],
        "jobs": args.jobs, "timeout_seconds": args.timeout,
        "min_free_bytes": 128 * 1024 * 1024,
        "version": "%s+%s" % (SOURCE_VERSION, SOURCE_COMMIT[:7]),
    }
    bid = "bg-%s-%s" % (target_key, sha_bytes(config.encode("utf-8"))[:10])
    final = work / "builds" / bid
    cached = None
    if (final / "manifest.json").is_file():
        try:
            m = json.loads((final / "manifest.json").read_text())
            if m.get("config_sha256") == sha_bytes(config.encode("utf-8")) and \
                    all((final / name).is_file() for name in m.get("outputs", {})):
                cached = m
        except Exception:
            cached = None
    if cached is None:
        builder = Builder(bconf)
        builder.build(config, build_id=bid)
        m = json.loads((final / "manifest.json").read_text())
        # Verify every published output again before using it.
        for name, rec in m["outputs"].items():
            p = final / name
            if not p.is_file() or p.stat().st_size != rec["bytes"] or sha_file(p) != rec["sha256"]:
                raise RuntimeError("built output verification failed for %s/%s" % (bid, name))
    else:
        m = cached
    return {
        "build_id": bid,
        "profile": spec["profile"],
        "config": config,
        "config_sha256": m["config_sha256"],
        "effective_config": m.get("effective_config"),
        "validation": m.get("validation"),
        "toolchain": m.get("toolchain"),
        "outputs": m.get("outputs"),
        "output_dir": str(final),
        "evidence": spec["evidence"],
        "reused": cached is not None,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--catalog", type=Path,
                    default=REPO / "artifacts/phase3f/bootguide-catalog.json")
    ap.add_argument("--source-archive", type=Path,
                    default=REPO / "mcu_builder/sources/klipper-v0.14.0.tar.gz")
    ap.add_argument("--work", type=Path, default=Path("/root/phase3f-build/bootguide-work"))
    ap.add_argument("--stage", type=Path, default=Path("/root/phase3f-build/bootguide-stage"))
    ap.add_argument("--toolchain-path", type=Path, action="append",
                    default=None, help="PATH entry containing arm-none-eabi/avr GCC (default /usr/bin)")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--timeout", type=float, default=900)
    ap.add_argument("--evidence", type=Path,
                    default=REPO / "artifacts/phase3f/bootguide-manifest.json")
    ap.add_argument("--reuse", action="store_true", help="reuse verified outputs in --work")
    ap.add_argument("--only", default="", help="comma-separated target keys (build subset)")
    ap.add_argument("--build-only", action="store_true",
                    help="with --only, build requested targets but do not stage")
    args = ap.parse_args(argv)
    if args.toolchain_path is None:
        args.toolchain_path = [Path("/usr/bin")]
    args.source_archive = args.source_archive.resolve()
    work = args.work.resolve()
    stage = args.stage.resolve()
    if not args.reuse and stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True, exist_ok=True)
    fw_stage = stage / "firmware"
    if fw_stage.exists():
        shutil.rmtree(fw_stage)
    fw_stage.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    entries = catalog["entries"]
    builds = {}
    selected = [k.strip() for k in args.only.split(",") if k.strip()] if args.only else list(TARGETS)
    unknown = [k for k in selected if k not in TARGETS]
    if unknown:
        raise SystemExit("unknown targets: %s" % ", ".join(unknown))
    for key in selected:
        spec = TARGETS[key]
        builds[key] = build_or_reuse(key, spec, work, args)
        print("built/reused", key, builds[key]["build_id"], flush=True)
    if args.build_only:
        return 0
    missing_builds = [k for k in TARGETS if k not in builds]
    if missing_builds:
        raise SystemExit("staging requires all targets; missing builds: %s" %
                         ", ".join(missing_builds))

    def output_path(target_key, source_name):
        return Path(builds[target_key]["output_dir"]) / source_name

    assets = {}
    for key, outputs in OUTPUTS.items():
        for rel, source_name in outputs:
            data = output_path(key, source_name).read_bytes()
            dest = fw_stage / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            assets[FW_ROOT + "/" + rel] = {
                "kind": "file", "rel": rel, "build": key,
                "source_output": source_name, "transform": "copy",
                "bytes": len(data), "sha256": sha_bytes(data),
                "models": [],
            }
    for key, outputs in SPECIAL_OUTPUTS.items():
        for rel, mode in outputs:
            data = output_path(key, "klipper.bin").read_bytes()
            if mode == "mks_xor":
                data = mks_robin_xor(data)
            elif mode != "klipper.bin":
                raise RuntimeError("unknown special transform")
            dest = fw_stage / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            assets[FW_ROOT + "/" + rel] = {
                "kind": "file", "rel": rel, "build": key,
                "source_output": "klipper.bin",
                "transform": ("mks_robin_xor" if mode == "mks_xor" else "copy"),
                "bytes": len(data), "sha256": sha_bytes(data),
                "models": [],
            }
    # Directory assets are represented by their generated member files.
    directory_assets = {}
    for rel in ("Q5-klipper", "SR-klipper"):
        files = {}
        for p in sorted((fw_stage / rel).iterdir()):
            if p.is_file():
                data = p.read_bytes()
                files[p.name] = {"bytes": len(data), "sha256": sha_bytes(data)}
        directory_assets[FW_ROOT + "/" + rel] = {
            "kind": "directory", "rel": rel, "files": files,
            "models": [],
        }

    # Populate reverse model links.
    def add_model_ref(path, mid):
        if path in assets:
            assets[path]["models"].append(mid)
        elif path in directory_assets:
            directory_assets[path]["models"].append(mid)

    for e in entries:
        mid = e["id"]
        if e.get("origin_bin", {}).get("path"):
            add_model_ref(e["origin_bin"]["path"], mid)
        if e.get("origin_serail_bin", {}).get("path"):
            add_model_ref(e["origin_serail_bin"]["path"], mid)
        if e.get("line_hex", {}).get("path"):
            add_model_ref(e["line_hex"]["path"], mid)
        if e.get("serial_line_hex", {}).get("path"):
            add_model_ref(e["serial_line_hex"]["path"], mid)

    special_model_notes = {
        1: "New HC32F460 builder profile: 168MHz Kconfig first/default choice; legacy vector confirms 0x8000 application base. Physical validation required.",
        13: "V4.2.2 config warns it may carry GD32F103 instead of STM32F103; the shared F103 28KiB build disables SWD at startup so it covers both documented chips.",
        14: "V4.2.2 config warns it may carry GD32F103 instead of STM32F103; the shared F103 28KiB build disables SWD at startup so it covers both documented chips.",
        15: "V4.2.2 config warns it may carry GD32F103 instead of STM32F103; the shared F103 28KiB build disables SWD at startup so it covers both documented chips.",
        33: "Shared vendor 64KiB F401 path is built with PA0 high because CR-10 Smart Pro requires it; the non-Pro CR-10 Smart config does not use PA0.",
        34: "Stock config requires PA0 GPIO high at startup; generated build sets CONFIG_INITIAL_PINS=PA0.",
        32: "Restored via genuine upstream STM32F103 64KiB bootloader support. Shared PA0-high build (same vendor asset for rows 32/35); non-Pro config does not use PA0. Offline build valid, physical MCU validation not run.",
        35: "Restored via genuine upstream STM32F103 64KiB bootloader support; stock config requires PA0 high. Shared vendor asset with row 32. Offline build valid, physical MCU validation not run. The F401 Smart Pro variant (row 34) remains available if the board really has STM32F401.",
        46: "Flsun Q5 directory contains both generated variants: Robin_nano.bin (STM32F103 28KiB USART3, MKS XOR) and Robin_nano35.bin (STM32F407 32KiB USART3 + !PC6,!PD13). F407 settings rest on community evidence; confirm board revision before flashing.",
        47: "Flsun SR directory contains Robin_nano_v3.bin (MKS Robin Nano V3: STM32F407 48KiB 8MHz USB) only. The legacy firmware.bin (early SKR variant) was not generated/validated; confirm board is MKS Robin Nano V3.",
        48: "Prusa Mini STM32F407 128KiB+512B bootloader, USB; direct flash request is forwarded to the original vendor implementation only when the generated asset path exists.",
    }

    models = []
    counts = {}
    for e in entries:
        mid = e["id"]
        eid = "bg-%02d" % mid
        m = {
            "id": eid, "catalog_id": mid, "group": e.get("group"),
            "printer_model": e.get("printer_model"), "chip_model": e.get("chip_model"),
            "version": e.get("version"), "origin_file": e.get("origin_file"),
            "config_install": {"status": "preserved", "source": e.get("origin_file")},
            "conditions": [],
        }
        if mid in special_model_notes:
            m["conditions"].append(special_model_notes[mid])

        card = {"applicable": bool(e.get("is_card"))}
        if card["applicable"]:
            path = e["origin_bin"]["path"]
            if path in directory_assets:
                card.update({"origin": path, "status": "generated",
                             "asset_kind": "directory",
                             "files": directory_assets[path]["files"]})
            elif path in assets:
                card.update({"origin": path, "status": "generated",
                             "asset_kind": "file", "bytes": assets[path]["bytes"],
                             "sha256": assets[path]["sha256"],
                             "build": assets[path]["build"]})
            else:
                card.update({"origin": path, "status": "blocked_missing_generated_asset",
                             "reason": "no proven v0.14 target/asset"})
        else:
            card.update({"status": "not_applicable"})
        m["card_firmware"] = card

        serial = {"applicable": bool(e.get("is_support_serial"))}
        if serial["applicable"]:
            path = e["origin_serail_bin"].get("path", "")
            if path in assets:
                serial.update({"origin": path, "status": "generated",
                               "bytes": assets[path]["bytes"],
                               "sha256": assets[path]["sha256"],
                               "build": assets[path]["build"]})
            else:
                serial.update({"origin": path, "status": "blocked_missing_generated_asset",
                               "reason": "serial interface not proven or vendor path conflicts across models"})
        else:
            serial.update({"status": "not_supported"})
        m["serial_firmware"] = serial

        line = {"applicable": bool(e.get("is_line"))}
        if line["applicable"]:
            lp = e["line_hex"].get("path", "")
            slp = e["serial_line_hex"].get("path", "")
            if lp in assets:
                line.update({"usb": {"origin": lp, "status": "generated",
                                     "bytes": assets[lp]["bytes"],
                                     "sha256": assets[lp]["sha256"],
                                     "build": assets[lp]["build"]}})
            else:
                line["usb"] = {"origin": lp, "status": "blocked_missing_generated_asset"}
            if slp:
                if slp in assets:
                    line["serial"] = {"origin": slp, "status": "generated",
                                      "bytes": assets[slp]["bytes"],
                                      "sha256": assets[slp]["sha256"],
                                      "build": assets[slp]["build"]}
                else:
                    line["serial"] = {"origin": slp, "status": "blocked_missing_generated_asset"}
            else:
                line["serial"] = {"status": "not_provided_by_vendor"}
            line["status"] = ("generated" if line["usb"]["status"] == "generated"
                              else "blocked_missing_generated_asset")
            line["dispatcher"] = ("forward to original vendor /settings/printer/bin line_write_printer; "
                                  "only manifest-listed config_url accepted")
        else:
            line.update({"status": "not_applicable"})
        m["direct_flash"] = line

        if e.get("is_card"):
            if card["status"] != "generated":
                overall = "blocked_unsupported_or_ambiguous"
            elif e.get("is_support_serial") and serial["status"] != "generated":
                overall = "restored_offline_usb_only"
            elif mid in (1, 13, 14, 15, 21, 22, 32, 33, 46, 47):
                overall = "restored_offline_conditional"
            elif mid == 47:
                overall = "restored_offline_conditional_mks_only"
            else:
                overall = "restored_offline"
        elif e.get("is_line"):
            overall = ("restored_offline_direct_flash" if line["status"] == "generated"
                       else "blocked_unsupported_or_ambiguous")
        else:
            overall = "blocked_unsupported_or_ambiguous"
        if mid == 20:
            overall = "blocked_unsupported"
            m["conditions"].append("GD32F303RET6 has no pinned Klipper v0.14 target/profile and no proven v0.14 build; legacy vendor binary remains quarantined only.")
        if mid in (32, 35):
            overall = "restored_offline_conditional"
        if mid == 47:
            overall = "restored_offline_conditional_mks_only"
        if mid == 21 or mid == 22:
            m["conditions"].append("Ender-5 S1 direct-serial wiring is not documented in stock/upstream configs; shared serial_401 build is USART2 for the S1 family and is unverified for this model. USB BootGuide flow is the supported default.")
        m["overall_status"] = overall
        counts[overall] = counts.get(overall, 0) + 1
        models.append(m)

    # Rebuild directory asset model lists after reverse links.
    for m in models:
        for key, rec in (("card_firmware", m["card_firmware"]),):
            if rec.get("asset_kind") == "directory":
                pass

    toolchains = {}
    for b in builds.values():
        toolchains.update(b.get("toolchain") or {})
    manifest = {
        "schema": "sonicpad-phase3f-bootguide-manifest/1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "scope": "offline generated BootGuide assets; no physical device/USB/printer",
        "source": {"klipper_version": SOURCE_VERSION, "commit": SOURCE_COMMIT,
                   "archive_sha256": SOURCE_SHA},
        "toolchain": toolchains,
        "firmware_root": FW_ROOT,
        "quarantine_root": QUARANTINE_ROOT,
        "policy": {
            "allowed_asset_sources_only": True,
            "block_quarantine_sources": True,
            "copy_verify_actual_bytes": True,
            "no_stale_legacy_fallback": True,
            "config_install_remains_stock": True,
        },
        "summary": {"models": len(models), "assets_files": len(assets),
                    "directory_assets": len(directory_assets),
                    "status_counts": counts},
        "blocked_builds": BLOCKED_TARGETS,
        # Keep host/private work paths out of the installed/public manifest.
        # `output_dir` is only a build-time handle and is not needed by the
        # runtime guard or by acceptance evidence.
        "builds": {key: {k: v for k, v in rec.items() if k != "output_dir"}
                   for key, rec in builds.items()},
        "assets": dict(sorted(assets.items())),
        "directory_assets": dict(sorted(directory_assets.items())),
        "models": models,
    }
    # Public evidence manifest excludes raw config text? Configs are sanitized and
    # public by design (no secrets), keep them for reproducibility.
    stage_manifest = stage / "bootguide-manifest.json"
    stage_manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                              encoding="utf-8")
    args.evidence.parent.mkdir(parents=True, exist_ok=True)
    args.evidence.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")
    readme = (
        "Phase 3F generated BootGuide firmware assets\n"
        "Source: pinned Klipper %s (%s).\n"
        "Legacy originals remain quarantined; this directory contains only\n"
        "version-matched generated assets listed in bootguide-manifest.json.\n"
        "Do not copy legacy quarantine files. Use Firmware Tools for custom\n"
        "needs. Flsun SR: MKS Robin Nano V3 only (Robin_nano_v3.bin); early\n"
        "SKR firmware.bin is intentionally not generated. Flsun Q5 directory has\n"
        "both board-variant names; confirm board revision before flashing.\n" %
        (SOURCE_VERSION, SOURCE_COMMIT[:7]))
    (stage / "README.txt").write_text(readme, encoding="utf-8")
    print(json.dumps({"models": len(models), "assets": len(assets),
                      "dirs": len(directory_assets), "status": counts,
                      "stage": str(stage), "manifest": str(args.evidence)},
                     sort_keys=True))
    return 0


def mks_robin_xor_selftest():
    b = bytes(range(256)) * 130
    o = mks_robin_xor(b)
    assert len(o) == len(b) and o[:320] == b[:320] and mks_robin_xor(o) == b
    return True


if __name__ == "__main__":
    mks_robin_xor_selftest()
    sys.exit(main())
