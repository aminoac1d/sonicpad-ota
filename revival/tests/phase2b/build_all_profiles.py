#!/usr/bin/env python3
"""Build one config for every implemented MCU profile (Phase 2B coverage)."""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, "/opt/sonicpad-mcu-builder")
from mcu_builder.core import Builder
from mcu_builder.profiles import PROFILES

OUT = os.environ.get("ALL_PROFILES_OUT", "/out")
JOBS = int(os.environ.get("ALL_PROFILES_JOBS", "4"))

STM32_BOOT = {
    "STM32F103": "CONFIG_STM32_FLASH_START_2000",
    "STM32F207": "CONFIG_STM32_FLASH_START_8000",
    "STM32F401": "CONFIG_STM32_FLASH_START_10000",
    "STM32F405": "CONFIG_STM32_FLASH_START_8000",
    "STM32F407": "CONFIG_STM32_FLASH_START_8000",
    "STM32F429": "CONFIG_STM32_FLASH_START_8000",
    "STM32F446": "CONFIG_STM32_FLASH_START_8000",
    "STM32F031": "CONFIG_STM32_FLASH_START_1000",
    "STM32F042": "CONFIG_STM32_FLASH_START_2000",
    "STM32F070": "CONFIG_STM32_FLASH_START_2000",
    "STM32F072": "CONFIG_STM32_FLASH_START_2000",
    "STM32H743": "CONFIG_STM32_FLASH_START_20000",
    "STM32H750": "CONFIG_STM32_FLASH_START_0000",
}


def make_config(p):
    fam = p["family"]
    if fam == "STM32":
        lines = ["# CONFIG_LOW_LEVEL_OPTIONS is not set", "CONFIG_MACH_STM32=y",
                 p["model_symbol"] + "=y", 'CONFIG_BOARD_DIRECTORY="stm32"',
                 'CONFIG_MCU="%s"' % p["mcu"], STM32_BOOT[p["key"]] + "=y",
                 "CONFIG_STM32_SERIAL_USART1=y", "CONFIG_SERIAL_BAUD=250000"]
    elif fam == "AVR":
        usb = p["model_symbol"] in ("CONFIG_MACH_at90usb1286", "CONFIG_MACH_at90usb646",
                                    "CONFIG_MACH_atmega32u4")
        lines = ["# CONFIG_LOW_LEVEL_OPTIONS is not set", "CONFIG_MACH_AVR=y",
                 "CONFIG_AVR_SELECT=y", p["model_symbol"] + "=y",
                 'CONFIG_BOARD_DIRECTORY="avr"', 'CONFIG_MCU="%s"' % p["mcu"],
                 "CONFIG_CLOCK_FREQ=16000000"]
        if usb:
            lines += ["CONFIG_AVR_USB=y", "CONFIG_USBSERIAL=y"]
        else:
            lines += ["CONFIG_AVR_SERIAL_UART0=y", "CONFIG_SERIAL_PORT=0",
                      "CONFIG_SERIAL_BAUD=250000"]
    elif fam == "ATSAMD":
        lines = ["CONFIG_MACH_ATSAMD=y", p["model_symbol"] + "=y",
                 'CONFIG_BOARD_DIRECTORY="atsamd"', 'CONFIG_MCU="%s"' % p["mcu"],
                 "CONFIG_SAMD_FLASH_START_0000=y", "CONFIG_CLOCK_REF_X32K=y",
                 "CONFIG_ATSAMD_USB=y"]
    elif fam == "ATSAM":
        lines = ["CONFIG_MACH_ATSAM=y", p["model_symbol"] + "=y",
                 'CONFIG_BOARD_DIRECTORY="atsam"', 'CONFIG_MCU="%s"' % p["mcu"],
                 "CONFIG_ATSAM_USB=y"]
    elif fam == "LPC176x":
        lines = ["CONFIG_MACH_LPC176X=y", p["model_symbol"] + "=y",
                 'CONFIG_BOARD_DIRECTORY="lpc176x"', 'CONFIG_MCU="%s"' % p["mcu"],
                 "CONFIG_LPC_FLASH_START_0000=y", "CONFIG_LPC_USB=y"]
    elif fam == "RP2040":
        lines = ["CONFIG_MACH_RPXXXX=y", "CONFIG_MACH_RP2040=y",
                 'CONFIG_BOARD_DIRECTORY="rp2040"', 'CONFIG_MCU="rp2040"',
                 "CONFIG_RPXXXX_FLASH_START_0100=y", "CONFIG_RPXXXX_USB=y"]
    elif fam == "HC32F460":
        lines = ["CONFIG_MACH_HC32F460=y", "CONFIG_HC32F460_SERIAL_PA7_PA8=y",
                 "CONFIG_HC32F460_FLASH_APPLICATION_ADDRESS_0x008000=y",
                 "CONFIG_HC32F460_CLOCK_SPEED_168M=y"]
    else:
        raise RuntimeError("unhandled family " + fam)
    return "\n".join(lines) + "\n"


def one(key, profile):
    b = Builder({
        "source_archive": "/opt/sonicpad-mcu-builder/mcu_builder/sources/klipper-v0.14.0.tar.gz",
        "workspace_root": "/tmp/all-profiles-work",
        "output_root": os.path.join(OUT, "builds"),
        "logs_root": "/tmp/all-profiles-logs",
        "jobs": 2, "timeout_seconds": 1800, "min_free_bytes": 64 * 1024 * 1024,
        "version": "v0.14.0+c9559fa",
    })
    bid = "cov-" + key
    t0 = time.time()
    try:
        r = b.build(make_config(profile), build_id=bid)
        m = r["manifest"]
        return {"profile": key, "family": profile["family"], "mcu": profile["mcu"],
                "result": "success", "seconds": round(time.time() - t0, 1),
                "primary": os.path.basename(r["config_url"]),
                "outputs": m["outputs"], "validation": m["validation"]}
    except Exception as ex:
        return {"profile": key, "family": profile["family"], "mcu": profile["mcu"],
                "result": "failed", "seconds": round(time.time() - t0, 1),
                "error": type(ex).__name__ + ": " + str(ex)}


def main():
    os.makedirs(os.path.join(OUT, "builds"), exist_ok=True)
    results = []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=JOBS) as ex:
        futures = {ex.submit(one, k, p): k for k, p in PROFILES.items()}
        for fut in as_completed(futures):
            r = fut.result()
            results.append(r)
            print(r["result"].upper(), r["profile"], r.get("error", r.get("primary", "")), flush=True)
    results.sort(key=lambda x: (x["family"], x["profile"]))
    summary = {
        "total_profiles": len(PROFILES),
        "success": sum(1 for r in results if r["result"] == "success"),
        "failed": sum(1 for r in results if r["result"] != "success"),
        "seconds": round(time.time() - t0, 1),
        "results": results,
    }
    with open(os.path.join(OUT, "all-profiles.json"), "w") as f:
        json.dump(summary, f, indent=2)
    print("SUMMARY", json.dumps({k: summary[k] for k in ("total_profiles", "success", "failed", "seconds")}))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
