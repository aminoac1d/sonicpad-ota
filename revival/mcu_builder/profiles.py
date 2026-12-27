"""Supported MCU profiles for the SonicPad local firmware builder.

The labels and flash/RAM numbers for the STM32 family come from the original
SonicPad frontend firmware configuration. Configuration-symbol names come from
the pinned Klipper v0.14.0 Kconfig. Each profile declares the bootloader offset,
flash geometry and communication interface so the builder can reject a config
that would produce an image for the wrong target/offset.
"""

# UI bootloader label -> (Kconfig symbol suffix, offset in bytes)
BOOTLOADER_SPECS = {
    "8KiB bootloader (stm32duino)": ("2000", 0x2000),
    "8KiB bootloader": ("2000", 0x2000),
    "20KiB bootloader": ("5000", 0x5000),
    "28KiB bootloader": ("7000", 0x7000),
    "32KiB bootloader": ("8000", 0x8000),
    "34KiB bootloader (Chitu v6 Bootloader)": ("8800", 0x8800),
    "64KiB bootloader": ("10000", 0x10000),
    "2KiB bootloader (HID Bootloader)": ("800", 0x800),
    "4KiB bootloader": ("1000", 0x1000),
    "16KiB bootloader (HID Bootloader)": ("4000", 0x4000),
    "48KiB bootloader (MKS Robin Nano V3)": ("C000", 0xC000),
    "128KiB bootloader with 512 byte offset (Prusa Buddy)": ("20200", 0x20200),
    "128KiB bootloader (SKR SE BX v2.0)": ("20000", 0x20000),
    "No bootloader": ("0000", 0),
}

# UI clock label -> Kconfig symbol
CLOCK_SYMBOLS = {
    "8 MHz crystal": "CONFIG_STM32_CLOCK_REF_8M",
    "12 MHz crystal": "CONFIG_STM32_CLOCK_REF_12M",
    "16 MHz crystal": "CONFIG_STM32_CLOCK_REF_16M",
    "25 MHz crystal": "CONFIG_STM32_CLOCK_REF_25M",
    "Internal clock": "CONFIG_STM32_CLOCK_REF_INTERNAL",
}

# UI communication-interface label -> (Kconfig symbol, kind)
INTERFACE_SYMBOLS = {
    "USB (on PA11/PA12)": ("CONFIG_STM32_USB_PA11_PA12", "usb"),
    "USB (on PA9/PA10)": ("CONFIG_STM32_USB_PA11_PA12_REMAP", "usb"),
    "Serial (on USART1 PA10/PA9)": ("CONFIG_STM32_SERIAL_USART1", "serial"),
    "Serial (on USART1 PB7/PB6)": ("CONFIG_STM32_SERIAL_USART1_ALT_PB7_PB6", "serial"),
    "Serial (on USART2 PA3/PA2)": ("CONFIG_STM32_SERIAL_USART2", "serial"),
    "Serial (on USART2 PA15/PA14)": ("CONFIG_STM32_SERIAL_USART2_ALT_PA15_PA14", "serial"),
    "Serial (on USART2 PD6/PD5)": ("CONFIG_STM32_SERIAL_USART2_ALT_PD6_PD5", "serial"),
    "Serial (on USART3 PB11/PB10)": ("CONFIG_STM32_SERIAL_USART3", "serial"),
    "Serial (on USART3 PD9/PD8)": ("CONFIG_STM32_SERIAL_USART3_ALT_PD9_PD8", "serial"),
    "Serial (on USART4 PA0/PA1)": ("CONFIG_STM32_SERIAL_UART4", "serial"),
    "CAN bus (on PA11/PA12)": ("CONFIG_STM32_CANBUS_PA11_PA12", "can"),
    "CAN bus (on PA9/PA10)": ("CONFIG_STM32_CANBUS_PA11_PA12_REMAP", "can"),
    "CAN bus (on PB8/PB9)": ("CONFIG_STM32_MMENU_CANBUS_PB8_PB9", "can"),
    "CAN bus (on PI9/PH13)": ("CONFIG_STM32_MMENU_CANBUS_PI9_PH13", "can"),
    "CAN bus (on PB5/PB6)": ("CONFIG_STM32_MMENU_CANBUS_PB5_PB6", "can"),
    "CAN bus (on PB12/PB13)": ("CONFIG_STM32_MMENU_CANBUS_PB12_PB13", "can"),
    "CAN bus (on PD0/PD1)": ("CONFIG_STM32_MMENU_CANBUS_PD0_PD1", "can"),
}

# UI processor model -> (Kconfig model symbol, MCU string, flash size, RAM start, RAM size, core clock)
STM32_MODELS = {
    "STM32F103": ("CONFIG_MACH_STM32F103", "stm32f103xe", 0x10000, 0x20000000, 0x5000, 72000000),
    "STM32F207": ("CONFIG_MACH_STM32F207", "stm32f207xx", 0x40000, 0x20000000, 0x20000, 120000000),
    "STM32F401": ("CONFIG_MACH_STM32F401", "stm32f401xc", 0x40000, 0x20000000, 0x10000, 84000000),
    "STM32F405": ("CONFIG_MACH_STM32F405", "stm32f405xx", 0x80000, 0x20000000, 0x20000, 168000000),
    "STM32F407": ("CONFIG_MACH_STM32F407", "stm32f407xx", 0x80000, 0x20000000, 0x20000, 168000000),
    "STM32F429": ("CONFIG_MACH_STM32F429", "stm32f429xx", 0x80000, 0x20000000, 0x20000, 168000000),
    "STM32F446": ("CONFIG_MACH_STM32F446", "stm32f446xx", 0x80000, 0x20000000, 0x20000, 180000000),
    "STM32F031": ("CONFIG_MACH_STM32F031", "stm32f031x6", 0x8000, 0x20000000, 0x1000, 48000000),
    "STM32F042": ("CONFIG_MACH_STM32F042", "stm32f042x6", 0x8000, 0x20000000, 0x1800, 48000000),
    "STM32F070": ("CONFIG_MACH_STM32F070", "stm32f070xb", 0x20000, 0x20000000, 0x4000, 48000000),
    "STM32F072": ("CONFIG_MACH_STM32F072", "stm32f072xb", 0x20000, 0x20000000, 0x4000, 48000000),
    "STM32H743": ("CONFIG_MACH_STM32H743", "stm32h743xx", 0x200000, 0x20000000, 0x20000, 400000000),
    "STM32H750": ("CONFIG_MACH_STM32H750", "stm32h750xx", 0x20000, 0x20000000, 0x20000, 480000000),
}

# Klipper's src/stm32/Kconfig declares FLASH_SIZE=0x10000 for the STM32F103
# family as the linker application-region length (the linker script places
# the region at CONFIG_FLASH_APPLICATION_ADDRESS with LENGTH=CONFIG_FLASH_SIZE).
# Upstream Klipper has explicitly supported the 64KiB bootloader offset on
# STM32F103 since commit 91a27ef (2016).  STM32F103xE high-density parts have
# 512KiB physical flash.  Keep both facts separate so validation can model
# the real hardware/linker geometry without allowing an over-large image.
PHYSICAL_FLASH_SIZES = {
    "STM32F103": 0x80000,
}


def _stm32_profile(model, verification=None):
    sym, mcu, flash, ram_start, ram_size, clock = STM32_MODELS[model]
    return {
        "key": model,
        "family": "STM32",
        "mcu": mcu,
        "machine": "arm",
        "arch_symbol": "CONFIG_MACH_STM32",
        "model_symbol": sym,
        "flash_base": 0x08000000,
        "flash_size": flash,
        "app_flash_size": flash,
        "physical_flash_size": PHYSICAL_FLASH_SIZES.get(model, flash),
        "ram_start": ram_start,
        "ram_size": ram_size,
        "clock_hz": clock,
        "bootloaders": {label: {"symbol": "CONFIG_STM32_FLASH_START_" + spec[0], "offset": spec[1]}
                        for label, spec in BOOTLOADER_SPECS.items()},
        "clocks": {label: {"symbol": symbol} for label, symbol in CLOCK_SYMBOLS.items()},
        "interfaces": {label: {"symbol": symbol, "kind": kind}
                       for label, (symbol, kind) in INTERFACE_SYMBOLS.items()},
        "verified_clock_ref": (verification or {}).get("clock_ref"),
        "verification_source": (verification or {}).get("source"),
    }


PROFILES = {}
for _model in STM32_MODELS:
    PROFILES[_model] = _stm32_profile(_model)

# Ender-3 S1 Plus is the priority target. The 8 MHz HSE value is corroborated
# by Creality's official Ender-3S1 F401 board variant (HSE_VALUE=8000000U) and
# by the official SonicPad STM32F401 prebuilt Klipper binaries, whose PLL
# register constant 0x07412A04 uniquely decodes to an 8 MHz HSE. 12/16/25 MHz
# and internal-clock builds program different PLL constants and are not the
# verified target configuration for this printer.
PROFILES["STM32F401"]["target_name"] = "Ender-3 S1 Plus"
PROFILES["STM32F401"]["verified_clock_ref"] = "8 MHz crystal"
PROFILES["STM32F401"]["verification_source"] = (
    "CrealityOfficial/Ender-3S1 F401 board build config HSE_VALUE=8000000U; "
    "official SonicPad STM32F401 prebuilt firmware PLLCFGR=0x07412A04 (8 MHz HSE)"
)

# Huada HC32F460 (Klipper v0.14.0 src/hc32f460/Kconfig and
# config/printer-creality-ender2pro-hc32-2022.cfg). This profile is builder
# support for the Ender-2 Pro HC32 board, not a reconstructed vendor UI menu:
# the stock UI's HC32 menu data is incomplete. The pinned Kconfig defaults
# select application address 0x8000 and 168 MHz; the vendor legacy HC32 image
# vector table (initial SP 0x20000000, reset 0x8071) independently confirms
# the 0x8000 application base. Flash is 256 KiB, SRAM 32 KiB.
PROFILES["HC32F460"] = {
    "key": "HC32F460",
    "family": "HC32F460",
    "mcu": "HC32F460",
    "machine": "arm",
    "arch_symbol": "CONFIG_MACH_HC32F460",
    "model_symbol": "CONFIG_MACH_HC32F460",
    "flash_base": 0,
    "flash_size": 0x40000,
    "ram_start": 0x1FFF8000,
    "ram_size": 0x8000,
    "clock_hz": 168000000,
    "bootloaders": {
        "8KiB bootloader (HC32F460 0x8000 application)": {
            "symbol": "CONFIG_HC32F460_FLASH_APPLICATION_ADDRESS_0x008000",
            "offset": 0x8000,
        },
        "48KiB bootloader (HC32F460 0xC000 application)": {
            "symbol": "CONFIG_HC32F460_FLASH_APPLICATION_ADDRESS_0x00C000",
            "offset": 0xC000,
        },
        "64KiB bootloader (HC32F460 0x10000 application)": {
            "symbol": "CONFIG_HC32F460_FLASH_APPLICATION_ADDRESS_0x010000",
            "offset": 0x10000,
        },
    },
    "clocks": {
        "168 MHz": {"symbol": "CONFIG_HC32F460_CLOCK_SPEED_168M"},
        "200 MHz": {"symbol": "CONFIG_HC32F460_CLOCK_SPEED_200M"},
    },
    "interfaces": {
        "Serial (PA7 & PA8)": {"symbol": "CONFIG_HC32F460_SERIAL_PA7_PA8", "kind": "serial"},
        "Serial (PA13 & PA14)": {"symbol": "CONFIG_HC32F460_SERIAL_PA13_PA14", "kind": "serial"},
        "Serial (PA3 & PA2)": {"symbol": "CONFIG_HC32F460_SERIAL_PA3_PA2", "kind": "serial"},
        "Serial (PH2 & PB10)": {"symbol": "CONFIG_HC32F460_SERIAL_PH2_PB10", "kind": "serial"},
        "Serial (PA15 & PA9)": {"symbol": "CONFIG_HC32F460_SERIAL_PA15_PA9", "kind": "serial"},
        "Serial (PC0 & PC1)": {"symbol": "CONFIG_HC32F460_SERIAL_PC0_PC1", "kind": "serial"},
    },
    "verified_clock_ref": None,
    "verification_source": (
        "pinned Klipper v0.14.0 config/printer-creality-ender2pro-hc32-2022.cfg "
        "and src/hc32f460/Kconfig (0x8000 default application, 168 MHz first choice); "
        "vendor legacy HC32 image vector reset 0x8071 confirms 0x8000 application base"
    ),
}

# AVR profiles (Klipper v0.14.0 src/avr/Kconfig). The AVR build has no MCU
# bootloader-offset choice, so the profile uses a synthetic "No bootloader"
# entry; the hex output is checked against the device flash capacity.
AVR_SPECS = {
    "atmega2560": (0x40000, 0x200, 0x2000),
    "atmega1280": (0x20000, 0x200, 0x2000),
    "at90usb1286": (0x20000, 0x200, 0x2000),
    "at90usb646": (0x10000, 0x200, 0x2000),
    "atmega32u4": (0x8000, 0x200, 0x1000),
    "atmega1284p": (0x20000, 0x200, 0x4000),
    "atmega644p": (0x10000, 0x200, 0x4000),
    "atmega328p": (0x8000, 0x200, 0x800),
    "atmega328": (0x8000, 0x200, 0x800),
    "atmega168": (0x4000, 0x200, 0x400),
}
AVR_CLOCKS = {
    "16000000": {"symbol": "CONFIG_AVR_FREQ_16000000", "hz": 16000000},
    "8000000": {"symbol": "CONFIG_AVR_FREQ_8000000", "hz": 8000000},
    "20000000": {"symbol": "CONFIG_AVR_FREQ_20000000", "hz": 20000000},
}
AVR_INTERFACES = {
    "SERIAL_UART0": {"symbol": "CONFIG_AVR_SERIAL_UART0", "kind": "serial"},
    "SERIAL_UART1": {"symbol": "CONFIG_AVR_SERIAL_UART1", "kind": "serial"},
    "SERIAL_UART2": {"symbol": "CONFIG_AVR_SERIAL_UART2", "kind": "serial"},
    "SERIAL_UART3": {"symbol": "CONFIG_AVR_SERIAL_UART3", "kind": "serial"},
    "USB": {"symbol": "CONFIG_AVR_USB", "kind": "usb"},
}
for _avr_model, (_flash, _ram, _stack) in AVR_SPECS.items():
    PROFILES["AVR_" + _avr_model] = {
        "key": _avr_model,
        "family": "AVR",
        "mcu": _avr_model,
        "machine": "avr",
        "arch_symbol": "CONFIG_MACH_AVR",
        "model_symbol": "CONFIG_MACH_" + _avr_model,
        "flash_base": 0,
        "flash_size": _flash,
        "flash_limit": _flash,
        "ram_start": 0,
        "ram_size": 0,
        "clock_hz": 16000000,
        "bootloaders": {"No bootloader": {"symbol": None, "offset": 0}},
        "clocks": AVR_CLOCKS,
        "interfaces": AVR_INTERFACES,
        "verified_clock_ref": None,
        "verification_source": None,
    }

# LPC176x (Klipper v0.14.0 src/lpc176x/Kconfig).
LPC_PROFILES = {
    "LPC1768": ("CONFIG_MACH_LPC1768", "lpc1768", 100000000),
    "LPC1769": ("CONFIG_MACH_LPC1769", "lpc1769", 120000000),
}
for _model, (_sym, _mcu, _hz) in LPC_PROFILES.items():
    PROFILES["LPC_" + _model] = {
        "key": _model, "family": "LPC176x", "mcu": _mcu, "machine": "arm",
        "arch_symbol": "CONFIG_MACH_LPC176X", "model_symbol": _sym,
        "flash_base": 0, "flash_size": 0x80000,
        "ram_start": 0x10000000, "ram_size": 0x7fe0, "clock_hz": _hz,
        "bootloaders": {
            "16KiB bootloader (Smoothieware bootloader)": {"symbol": "CONFIG_LPC_FLASH_START_4000", "offset": 0x4000},
            "No bootloader": {"symbol": "CONFIG_LPC_FLASH_START_0000", "offset": 0},
        },
        "clocks": {str(_hz): {"symbol": None, "hz": _hz}},
        "interfaces": {
            "USB": {"symbol": "CONFIG_LPC_USB", "kind": "usb"},
            "Serial (on UART0 P0.3/P0.2)": {"symbol": "CONFIG_LPC_SERIAL_UART0_P03_P02", "kind": "serial"},
            "Serial (on UART3 P4.29/P4.28)": {"symbol": "CONFIG_LPC_SERIAL_UART3_P429_P428", "kind": "serial"},
            "CAN bus (CAN1 on P0.0/P0.1)": {"symbol": "CONFIG_LPC_MMENU_CANBUS_P0_0_P0_1", "kind": "can"},
        },
        "verified_clock_ref": None, "verification_source": None,
    }

# ATSAMD (Klipper v0.14.0 src/atsamd/Kconfig). UI data for this family has
# empty option values in the vendor bundle, but the builder can still accept a
# complete explicit .config and validate it.
ATSAMD_MODELS = {
    "SAMD21G18": ("CONFIG_MACH_SAMD21G18", "samd21g18a", 0x40000, 0x8000, 48000000),
    "SAMD21E18": ("CONFIG_MACH_SAMD21E18", "samd21e18a", 0x40000, 0x8000, 48000000),
    "SAMD21E15": ("CONFIG_MACH_SAMD21E15", "samd21e15a", 0x8000, 0x1000, 48000000),
    "SAMD51G19": ("CONFIG_MACH_SAMD51G19", "samd51g19a", 0x80000, 0x30000, 120000000),
    "SAMD51J19": ("CONFIG_MACH_SAMD51J19", "samd51j19a", 0x80000, 0x30000, 120000000),
    "SAMD51N19": ("CONFIG_MACH_SAMD51N19", "samd51n19a", 0x80000, 0x30000, 120000000),
    "SAMD51P20": ("CONFIG_MACH_SAMD51P20", "samd51p20a", 0x100000, 0x40000, 120000000),
}
for _model, (_sym, _mcu, _flash, _ram, _hz) in ATSAMD_MODELS.items():
    PROFILES["ATSAMD_" + _model] = {
        "key": _model, "family": "ATSAMD", "mcu": _mcu, "machine": "arm",
        "arch_symbol": "CONFIG_MACH_ATSAMD", "model_symbol": _sym,
        "flash_base": 0, "flash_size": _flash, "ram_start": 0x20000000, "ram_size": _ram,
        "clock_hz": _hz,
        "bootloaders": {
            "8KiB bootloader (Arduino Zero)": {"symbol": "CONFIG_SAMD_FLASH_START_2000", "offset": 0x2000},
            "16KiB bootloader (Arduino M0)": {"symbol": "CONFIG_SAMD_FLASH_START_4000", "offset": 0x4000},
            "No bootloader": {"symbol": "CONFIG_SAMD_FLASH_START_0000", "offset": 0},
        },
        "clocks": {
            "32.768Khz crystal": {"symbol": "CONFIG_CLOCK_REF_X32K"},
            "Internal clock": {"symbol": "CONFIG_CLOCK_REF_INTERNAL"},
        },
        "interfaces": {
            "USB": {"symbol": "CONFIG_ATSAMD_USB", "kind": "usb"},
            "Serial": {"symbol": "CONFIG_ATSAMD_SERIAL", "kind": "serial"},
        },
        "verified_clock_ref": None, "verification_source": None,
    }

# RP2040 (Klipper v0.14.0 src/rp2040/Kconfig).
PROFILES["RP2040"] = {
    "key": "RP2040", "family": "RP2040", "mcu": "rp2040", "machine": "arm",
    "arch_symbol": "CONFIG_MACH_RPXXXX", "model_symbol": "CONFIG_MACH_RP2040",
    "flash_base": 0x10000000, "flash_size": 0x200000,
    "ram_start": 0x20000000, "ram_size": 0x42000, "clock_hz": 12000000,
    "bootloaders": {
        "No bootloader (stage2 at 0x100)": {"symbol": "CONFIG_RPXXXX_FLASH_START_0100", "offset": 0x100},
        "16KiB bootloader": {"symbol": "CONFIG_RPXXXX_FLASH_START_4000", "offset": 0x4000},
    },
    "clocks": {"12 MHz fixed": {"symbol": None, "hz": 12000000}},
    "interfaces": {
        "USB": {"symbol": "CONFIG_RPXXXX_USB", "kind": "usb"},
        "Serial (on UART0 GPIO0/GPIO1)": {"symbol": "CONFIG_RPXXXX_SERIAL_UART0_PINS_0_1", "kind": "serial"},
        "Serial (on UART0 GPIO12/GPIO13)": {"symbol": "CONFIG_RPXXXX_SERIAL_UART0_PINS_12_13", "kind": "serial"},
        "CAN bus": {"symbol": "CONFIG_RPXXXX_CANBUS", "kind": "can"},
    },
    "verified_clock_ref": None, "verification_source": None,
}

# SAM3/SAM4/SAME70 (Klipper v0.14.0 src/atsam/Kconfig). The original UI's
# ATSAM option list was empty, so these profiles are explicit builder support
# for the upstream-supported family rather than reconstructed UI labels.
ATSAM_MODELS = {
    "SAM3X8E": ("CONFIG_MACH_SAM3X8E", "sam3x8e", 0x80000, 0x80000, 0x18000, 0x20000000, 84000000),
    "SAM3X8C": ("CONFIG_MACH_SAM3X8C", "sam3x8c", 0x80000, 0x80000, 0x18000, 0x20000000, 84000000),
    "SAM4S8C": ("CONFIG_MACH_SAM4S8C", "sam4s8c", 0x80000, 0x400000, 0x20000, 0x20000000, 120000000),
    "SAM4E8E": ("CONFIG_MACH_SAM4E8E", "sam4e8e", 0x80000, 0x400000, 0x20000, 0x20000000, 120000000),
    "SAME70Q20B": ("CONFIG_MACH_SAME70Q20B", "same70q20b", 0x20000, 0x0, 0x20000, 0x20400000, 300000000),
}
for _model, (_sym, _mcu, _flash, _base, _ram, _ramstart, _hz) in ATSAM_MODELS.items():
    PROFILES["ATSAM_" + _model] = {
        "key": _model, "family": "ATSAM", "mcu": _mcu, "machine": "arm",
        "arch_symbol": "CONFIG_MACH_ATSAM", "model_symbol": _sym,
        "flash_base": _base, "flash_size": _flash,
        "ram_start": _ramstart, "ram_size": _ram, "clock_hz": _hz,
        "bootloaders": {"No bootloader": {"symbol": None, "offset": 0}},
        "clocks": {str(_hz): {"symbol": None, "hz": _hz}},
        "interfaces": {
            "USB": {"symbol": "CONFIG_ATSAM_USB", "kind": "usb"},
            "Serial": {"symbol": "CONFIG_ATSAM_SERIAL", "kind": "serial"},
        },
        "verified_clock_ref": None, "verification_source": None,
    }
PROFILES["ATSAM_SAME70Q20B"]["interfaces"].update({
    "CAN bus (on PC12/PD12)": {"symbol": "CONFIG_ATSAM_MMENU_CANBUS_PC12_PD12", "kind": "can"},
    "CAN bus (on PB3/PB2)": {"symbol": "CONFIG_ATSAM_MMENU_CANBUS_PB3_PB2", "kind": "can"},
})


def profile_by_mcu(mcu):
    for p in PROFILES.values():
        if p["mcu"] == mcu:
            return p
    return None


def profile_by_key(key):
    return PROFILES.get(key)
