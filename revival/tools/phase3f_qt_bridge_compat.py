#!/usr/bin/env python3
"""Translate a physical vendor Qt ``compileConfig`` request to Klipper v0.14.

The vendor qt-browser bridge on physical RC4 emits an old/incomplete config
(legacy ``CONFIG_FLASH_START``/``CONFIG_USBSERIAL`` symbols plus empty
clock/interface choices).  The request parameters captured from the original
UI still contain the selected MCU, bootloader, clock and interface.  This
module turns that request into an explicit config for the pinned Klipper
v0.14.0 Kconfig and validates it against the builder's profile tables, which
are themselves derived from ``src/Kconfig`` and ``src/stm32/Kconfig`` in
``mcu_builder/sources/klipper-v0.14.0.tar.gz``.

The adapter is data-driven for every supported STM32 processor selector.  It
has no F401-specific branch.  Missing/unknown/conflicting values fail closed.
"""
import re
import sys
from pathlib import Path

try:
    from mcu_builder import profiles
except ImportError:  # repo tests run from revival/tools without PYTHONPATH
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from mcu_builder import profiles


class QtBridgeCompatError(ValueError):
    """The physical Qt request cannot be mapped unambiguously to v0.14."""


CLOCK_HZ_BY_LABEL = {
    "8 MHz crystal": "8000000",
    "12 MHz crystal": "12000000",
    "16 MHz crystal": "16000000",
    "25 MHz crystal": "25000000",
    "Internal clock": "1",
}

ALIASES = {
    "controller": ("controller", "microController"),
    "mcu": ("MCU", "processorModel"),
    "bootloader": ("Bootloader", "bootloaderOffset"),
    "clock": ("Clock", "clockReference"),
    "interface": ("Interface", "communicationInterface"),
}


def _text(value, field):
    if isinstance(value, bool) or value is None:
        raise QtBridgeCompatError("%s must be a non-empty string" % field)
    if isinstance(value, (int, float)):
        value = str(value)
    if not isinstance(value, str) or not value.strip():
        raise QtBridgeCompatError("%s must be a non-empty string" % field)
    return value.strip()


def _one(req, field):
    names = ALIASES[field]
    values = [(name, req[name]) for name in names if name in req]
    if not values:
        raise QtBridgeCompatError("missing required field %s" % names[0])
    normalized = [(name, _text(value, name)) for name, value in values]
    first = normalized[0][1]
    for name, value in normalized[1:]:
        if value != first:
            raise QtBridgeCompatError(
                "ambiguous %s: %s=%r conflicts with %s=%r"
                % (field, normalized[0][0], first, name, value))
    return first


def _int_value(value, field, minimum=None, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise QtBridgeCompatError("%s must be an integer" % field)
    try:
        number = int(str(value).strip(), 10)
    except (TypeError, ValueError):
        raise QtBridgeCompatError("%s must be a base-10 integer: %r" % (field, value))
    if minimum is not None and number < minimum:
        raise QtBridgeCompatError("%s is below minimum %s" % (field, minimum))
    if maximum is not None and number > maximum:
        raise QtBridgeCompatError("%s is above maximum %s" % (field, maximum))
    return number


def _resolve_model(req):
    raw = _one(req, "mcu")
    if raw in profiles.STM32_MODELS:
        model = raw
    else:
        matches = [key for key, spec in profiles.STM32_MODELS.items()
                   if spec[1] == raw or spec[1] == raw.lower()]
        if len(matches) != 1:
            raise QtBridgeCompatError("unknown STM32 processor selector: %r" % raw)
        model = matches[0]
    return model, profiles.PROFILES[model]


def _selector_matches(req, field, table):
    """Resolve a label or raw UI value to exactly one profile choice."""
    raw = _one(req, field)
    return raw


def _resolve_bootloader(req, profile):
    raw = _one(req, "bootloader")
    matches = []
    raw_hex = raw.strip()
    if raw_hex.lower().startswith("0x"):
        raw_hex = raw_hex[2:]
    numeric = int(raw_hex, 16) if re.fullmatch(r"[0-9A-Fa-f]+", raw_hex) else None
    for label, (suffix, offset) in profiles.BOOTLOADER_SPECS.items():
        symbol = "CONFIG_STM32_FLASH_START_" + suffix
        if raw == label or (numeric is not None and offset == numeric):
            matches.append((label, suffix, offset, symbol))
    by_symbol = {}
    for item in matches:
        by_symbol.setdefault((item[3], item[2]), []).append(item)
    if not by_symbol:
        raise QtBridgeCompatError("unknown bootloader selector: %r" % raw)
    if len(by_symbol) != 1:
        raise QtBridgeCompatError("ambiguous bootloader selector: %r" % raw)
    choices = next(iter(by_symbol.values()))
    label, suffix, offset, symbol = sorted(choices, key=lambda x: x[0])[0]
    if symbol not in [v["symbol"] for v in profile["bootloaders"].values()]:
        raise QtBridgeCompatError("bootloader %s is not in profile %s" % (symbol, profile["key"]))
    physical = profile.get("physical_flash_size", profile["flash_size"])
    if offset >= physical:
        raise QtBridgeCompatError("bootloader offset exceeds physical flash size")
    return {"label": label, "symbol": symbol, "offset": offset}


def _resolve_clock(req, profile):
    raw = _one(req, "clock")
    matches = []
    for label, symbol in profiles.CLOCK_SYMBOLS.items():
        if label not in CLOCK_HZ_BY_LABEL:
            raise QtBridgeCompatError("no Kconfig clock frequency for %s" % label)
        hz = CLOCK_HZ_BY_LABEL[label]
        short = symbol[len("CONFIG_STM32_CLOCK_REF_"):]
        aliases = {label, symbol, symbol[len("CONFIG_"):], "CLOCK_REF_" + short,
                   short, str(hz), "0x%X" % int(hz) if hz != "1" else "1"}
        if raw in aliases:
            matches.append((label, symbol, hz))
    uniq = {(m[1], m[2]) for m in matches}
    if not uniq:
        raise QtBridgeCompatError("unknown clock reference selector: %r" % raw)
    if len(uniq) != 1:
        raise QtBridgeCompatError("ambiguous clock reference selector: %r" % raw)
    label, symbol, hz = matches[0]
    if symbol not in [v["symbol"] for v in profile["clocks"].values()]:
        raise QtBridgeCompatError("clock %s is not in profile %s" % (symbol, profile["key"]))
    return {"label": label, "symbol": symbol, "hz": hz}


def _interface_index():
    labels = {}
    raw = {}
    for label, (symbol, kind) in profiles.INTERFACE_SYMBOLS.items():
        entry = (label, symbol, kind)
        labels[label] = entry
        if symbol.startswith("CONFIG_STM32_"):
            alias = symbol[len("CONFIG_STM32_"):]
            if alias.startswith("MMENU_"):
                alias = alias[len("MMENU_"):]
            raw.setdefault(alias, set()).add(entry)
            if alias.startswith("SERIAL_UART"):
                raw.setdefault(alias.replace("SERIAL_UART", "SERIAL_USART", 1),
                               set()).add(entry)
        raw.setdefault(symbol, set()).add(entry)
        raw.setdefault(symbol[len("CONFIG_"):], set()).add(entry)
    return labels, raw


def _resolve_interface(req, profile):
    raw_value = _one(req, "interface")
    labels, raw = _interface_index()
    matches = set()
    if raw_value in labels:
        matches.add(labels[raw_value])
    if raw_value in raw:
        matches.update(raw[raw_value])
    if not matches:
        raise QtBridgeCompatError("unknown communication interface selector: %r" % raw_value)
    if len(matches) != 1:
        raise QtBridgeCompatError("ambiguous communication interface selector: %r" % raw_value)
    label, symbol, kind = next(iter(matches))
    if symbol not in [v["symbol"] for v in profile["interfaces"].values()]:
        raise QtBridgeCompatError("interface %s is not in profile %s" % (symbol, profile["key"]))
    return {"label": label, "symbol": symbol, "kind": kind}


def _hex_or_int(value, field):
    raw = _text(value, field)
    if not re.fullmatch(r"0[xX][0-9A-Fa-f]{1,8}|[0-9]{1,10}", raw):
        raise QtBridgeCompatError("%s must be hexadecimal or decimal" % field)
    number = int(raw, 0)
    if not 0 <= number <= 0xFFFF:
        raise QtBridgeCompatError("%s is outside 16-bit range" % field)
    return "0x%04x" % number


def _quote_value(value, field):
    if not isinstance(value, str) or len(value) > 128:
        raise QtBridgeCompatError("%s must be a short string" % field)
    if not re.fullmatch(r"[A-Za-z0-9_.,:-]*", value):
        raise QtBridgeCompatError("%s contains unsupported characters" % field)
    return '"%s"' % value


def _check_legacy_config(legacy, profile):
    if legacy is None:
        return
    if not isinstance(legacy, str) or not legacy.strip():
        raise QtBridgeCompatError("legacy Qt config is missing")
    active = {}
    for line in legacy.splitlines():
        line = line.strip()
        if not line.startswith("CONFIG_") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        active[key] = value.strip()
    mcu = active.get("CONFIG_MCU", "").strip().strip('"')
    if mcu != profile["mcu"]:
        raise QtBridgeCompatError(
            "legacy Qt config MCU %r does not match requested %s (%s)"
            % (mcu, profile["key"], profile["mcu"]))
    if active.get(profile["model_symbol"]) != "y":
        raise QtBridgeCompatError(
            "legacy Qt config lacks %s=y for requested %s"
            % (profile["model_symbol"], profile["key"]))
    if "CONFIG_CLOCK_FREQ" in active:
        try:
            clock_hz = int(active["CONFIG_CLOCK_FREQ"], 10)
        except ValueError:
            raise QtBridgeCompatError("legacy Qt config has invalid CONFIG_CLOCK_FREQ")
        if clock_hz != profile["clock_hz"]:
            raise QtBridgeCompatError(
                "legacy Qt config clock %d does not match %s core clock %d"
                % (clock_hz, profile["key"], profile["clock_hz"]))


def adapt_qt_request_detail(request, legacy_config=None):
    """Return validated modern config and mapping details for one Qt request."""
    if not isinstance(request, dict):
        raise QtBridgeCompatError("qt_request must be an object")
    controller = _one(request, "controller")
    if controller not in ("STM32", "STMicroelectronics STM32"):
        raise QtBridgeCompatError("unsupported controller for STM32 Qt adapter: %r" % controller)
    model, profile = _resolve_model(request)
    boot = _resolve_bootloader(request, profile)
    clock = _resolve_clock(request, profile)
    interface = _resolve_interface(request, profile)
    _check_legacy_config(legacy_config, profile)
    extra = request.get("extraOptions", False)
    if not isinstance(extra, bool):
        raise QtBridgeCompatError("extraOptions must be boolean")
    lines = []
    lines.append("CONFIG_LOW_LEVEL_OPTIONS=y" if extra
                 else "# CONFIG_LOW_LEVEL_OPTIONS is not set")
    lines += [
        "CONFIG_MACH_STM32=y",
        "CONFIG_MACH_%s=y" % model,
        'CONFIG_BOARD_DIRECTORY="stm32"',
        'CONFIG_MCU="%s"' % profile["mcu"],
        "%s=y" % boot["symbol"],
        "CONFIG_STM32_CLOCK_REF_%s=y" % clock["symbol"][len("CONFIG_STM32_CLOCK_REF_"):],
        "CONFIG_CLOCK_REF_FREQ=%s" % clock["hz"],
        "%s=y" % interface["symbol"],
    ]
    if interface["kind"] == "serial":
        baud = request.get("Baud_rate", 250000)
        baud = _int_value(baud, "Baud_rate", 1200, 4000000)
        lines.append("CONFIG_SERIAL_BAUD=%d" % baud)
    elif interface["kind"] == "can":
        can = request.get("CAN_bus_speed", 1000000)
        can = _int_value(can, "CAN_bus_speed", 1, 1000000)
        lines.append("CONFIG_CANBUS_FREQUENCY=%d" % can)
    if extra:
        if "DISABLE_SWD" in request and request["DISABLE_SWD"]:
            if not isinstance(request["DISABLE_SWD"], bool):
                raise QtBridgeCompatError("DISABLE_SWD must be boolean")
            if model != "STM32F103":
                raise QtBridgeCompatError(
                    "DISABLE_SWD is only available on STM32F103 GigaDevice clones")
            lines.append("CONFIG_STM32F103GD_DISABLE_SWD=y")
        gpio = request.get("GPIO_pins", "")
        if gpio not in ("", None):
            lines.append("CONFIG_INITIAL_PINS=%s" % _quote_value(gpio, "GPIO_pins"))
        if interface["kind"] == "usb":
            if "USB_vendor_ID" in request:
                lines.append("CONFIG_USB_VENDOR_ID=%s" %
                             _hex_or_int(request["USB_vendor_ID"], "USB_vendor_ID"))
            if "USB_device_ID" in request:
                lines.append("CONFIG_USB_DEVICE_ID=%s" %
                             _hex_or_int(request["USB_device_ID"], "USB_device_ID"))
            chip = request.get("usbSerialNumberChip", False)
            if not isinstance(chip, bool):
                raise QtBridgeCompatError("usbSerialNumberChip must be boolean")
            if chip:
                lines.append("CONFIG_USB_SERIAL_NUMBER_CHIPID=y")
            else:
                lines.append("# CONFIG_USB_SERIAL_NUMBER_CHIPID is not set")
                if "USB_serial_number" in request and request["USB_serial_number"] != "":
                    lines.append("CONFIG_USB_SERIAL_NUMBER=%s" %
                                 _quote_value(request["USB_serial_number"], "USB_serial_number"))
    return {
        "config_text": "\n".join(lines) + "\n",
        "model": model,
        "profile": profile["key"],
        "bootloader": boot,
        "clock": clock,
        "interface": interface,
    }


def adapt_qt_request(request, legacy_config=None):
    """Return only the modern Klipper v0.14 config text."""
    return adapt_qt_request_detail(request, legacy_config)["config_text"]
