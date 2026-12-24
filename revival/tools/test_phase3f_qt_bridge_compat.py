"""Regression tests for the physical vendor Qt bridge request adapter."""
import json
from pathlib import Path
import sys
import tarfile
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import phase3f_qt_bridge_compat as compat  # noqa: E402
from mcu_builder import profiles  # noqa: E402

FIXTURE = HERE.parent / "artifacts/phase3f/qt-bridge/physical-requests.json"


def make_request(model="STM32F401", bootloader="64KiB bootloader",
                 clock="8 MHz crystal", interface="Serial (on USART1 PA10/PA9)",
                 **extra):
    req = {"controller": "STM32", "MCU": model, "Bootloader": bootloader,
           "Clock": clock, "Interface": interface, "extraOptions": False,
           "GPIO_pins": "", "USB_vendor_ID": "0x1d50", "USB_device_ID": "0x614e",
           "USB_serial_number": "12345", "usbSerialNumberChip": False}
    req.update(extra)
    return req


def legacy_for(model, clock_hz=None):
    spec = profiles.STM32_MODELS[model]
    hz = clock_hz if clock_hz is not None else spec[5]
    return ('CONFIG_MACH_STM32=y\nCONFIG_MACH_%s=y\nCONFIG_MCU="%s"\n'
            'CONFIG_CLOCK_FREQ=%s\nCONFIG_FLASH_START=0x8000000\n'
            % (model, spec[1], hz))


class RealPhysicalRequestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads(FIXTURE.read_text("utf-8"))

    def test_fixture_contains_two_real_attempts(self):
        self.assertEqual(len(self.fixture["attempts"]), 2)
        self.assertEqual([a["build_id"] for a in self.fixture["attempts"]],
                         ["82e00d38c2be452d9c12bcf89e6866cb",
                          "4d61b71f72684dea81cfaf9295b20c36"])
        for attempt in self.fixture["attempts"]:
            self.assertEqual(attempt["request"]["method"], "compileConfig")
            self.assertEqual(attempt["legacy_response"]["code"], 100)
            self.assertIsNotNone(attempt["failure_log"])

    def test_real_attempt_1_maps_16k_usb_to_modern_config(self):
        a = self.fixture["attempts"][0]
        detail = compat.adapt_qt_request_detail(
            a["request"]["params"], a["legacy_response"]["data"])
        cfg = detail["config_text"]
        self.assertEqual(detail["model"], "STM32F401")
        self.assertEqual(detail["bootloader"]["label"], "16KiB bootloader (HID Bootloader)")
        self.assertEqual(detail["bootloader"]["symbol"], "CONFIG_STM32_FLASH_START_4000")
        self.assertEqual(detail["interface"]["kind"], "usb")
        self.assertEqual(detail["interface"]["symbol"], "CONFIG_STM32_USB_PA11_PA12")
        self.assertEqual(detail["clock"]["hz"], "8000000")
        self.assertIn("CONFIG_STM32_FLASH_START_4000=y", cfg)
        self.assertIn("CONFIG_STM32_USB_PA11_PA12=y", cfg)
        self.assertIn("CONFIG_STM32_CLOCK_REF_8M=y", cfg)
        self.assertIn("CONFIG_CLOCK_REF_FREQ=8000000", cfg)
        self.assertIn("# CONFIG_LOW_LEVEL_OPTIONS is not set", cfg)
        self.assertNotIn("CONFIG_STM32_SERIAL_USART1=y", cfg)
        self.assertNotIn("CONFIG_FLASH_START=", cfg)
        self.assertNotIn("CONFIG_USB_VENDOR_ID", cfg)

    def test_real_attempt_2_maps_64k_usart1_to_modern_config(self):
        a = self.fixture["attempts"][1]
        detail = compat.adapt_qt_request_detail(
            a["request"]["params"], a["legacy_response"]["data"])
        cfg = detail["config_text"]
        self.assertEqual(detail["bootloader"]["symbol"], "CONFIG_STM32_FLASH_START_10000")
        self.assertEqual(detail["interface"]["symbol"], "CONFIG_STM32_SERIAL_USART1")
        self.assertEqual(detail["clock"]["symbol"], "CONFIG_STM32_CLOCK_REF_8M")
        self.assertIn("CONFIG_STM32_FLASH_START_10000=y", cfg)
        self.assertIn("CONFIG_STM32_SERIAL_USART1=y", cfg)
        self.assertIn("CONFIG_SERIAL_BAUD=250000", cfg)
        self.assertIn("CONFIG_CLOCK_REF_FREQ=8000000", cfg)
        self.assertNotIn("CONFIG_STM32_USB_PA11_PA12=y", cfg)
        self.assertNotIn("CONFIG_USB_VENDOR_ID", cfg)

    def test_legacy_config_disagreement_is_rejected(self):
        a = self.fixture["attempts"][1]
        legacy = a["legacy_response"]["data"]
        with self.assertRaises(compat.QtBridgeCompatError):
            compat.adapt_qt_request_detail(a["request"]["params"],
                                           legacy.replace("CONFIG_MCU=\"stm32f401xc\"",
                                                          "CONFIG_MCU=\"stm32f103xe\""))
        with self.assertRaises(compat.QtBridgeCompatError):
            compat.adapt_qt_request_detail(a["request"]["params"],
                                           legacy.replace("CONFIG_CLOCK_FREQ=84000000",
                                                          "CONFIG_CLOCK_FREQ=72000000"))


class AllSelectorCoverageTests(unittest.TestCase):
    def test_all_13_stm32_models_map_without_f401_hardcode(self):
        self.assertEqual(len(profiles.STM32_MODELS), 13)
        for model, spec in profiles.STM32_MODELS.items():
            req = make_request(model=model, bootloader="No bootloader")
            detail = compat.adapt_qt_request_detail(req)
            cfg = detail["config_text"]
            self.assertEqual(detail["model"], model)
            self.assertIn("CONFIG_MACH_%s=y" % model, cfg)
            self.assertIn('CONFIG_MCU="%s"' % spec[1], cfg)
            self.assertIn("CONFIG_STM32_FLASH_START_0000=y", cfg)
            self.assertIn("CONFIG_CLOCK_REF_FREQ=8000000", cfg)
        source = (HERE / "phase3f_qt_bridge_compat.py").read_text("utf-8")
        self.assertNotIn('"STM32F401"', source)

    def test_all_bootloader_labels_and_raw_offsets_map(self):
        for label, (suffix, offset) in profiles.BOOTLOADER_SPECS.items():
            req = make_request(bootloader=label)
            cfg = compat.adapt_qt_request(req)
            self.assertIn("CONFIG_STM32_FLASH_START_%s=y" % suffix, cfg, label)
            for raw in (suffix, "0x" + suffix, hex(offset)[2:]):
                cfg2 = compat.adapt_qt_request(make_request(bootloader=raw))
                self.assertIn("CONFIG_STM32_FLASH_START_%s=y" % suffix, cfg2, raw)

    def test_all_clock_labels_and_values_map(self):
        for label, symbol in profiles.CLOCK_SYMBOLS.items():
            hz = compat.CLOCK_HZ_BY_LABEL[label]
            for value in (label, hz, symbol, symbol[len("CONFIG_"):]):
                cfg = compat.adapt_qt_request(make_request(clock=value))
                self.assertIn("%s=y" % symbol, cfg, value)
                self.assertIn("CONFIG_CLOCK_REF_FREQ=%s" % hz, cfg, value)

    def test_all_interface_labels_map_with_kind_and_defaults(self):
        for label, (symbol, kind) in profiles.INTERFACE_SYMBOLS.items():
            cfg = compat.adapt_qt_request(make_request(interface=label))
            self.assertIn("%s=y" % symbol, cfg, label)
            if kind == "serial":
                self.assertIn("CONFIG_SERIAL_BAUD=250000", cfg, label)
            elif kind == "can":
                self.assertIn("CONFIG_CANBUS_FREQUENCY=1000000", cfg, label)

    def test_raw_interface_values_from_physical_ui_map(self):
        raw_values = {
            "USB_PA11_PA12": "CONFIG_STM32_USB_PA11_PA12",
            "USB_PA11_PA12_REMAP": "CONFIG_STM32_USB_PA11_PA12_REMAP",
            "SERIAL_USART1": "CONFIG_STM32_SERIAL_USART1",
            "SERIAL_USART1_ALT_PB7_PB6": "CONFIG_STM32_SERIAL_USART1_ALT_PB7_PB6",
            "SERIAL_USART2": "CONFIG_STM32_SERIAL_USART2",
            "SERIAL_USART2_ALT_PA15_PA14": "CONFIG_STM32_SERIAL_USART2_ALT_PA15_PA14",
            "SERIAL_USART2_ALT_PD6_PD5": "CONFIG_STM32_SERIAL_USART2_ALT_PD6_PD5",
            "SERIAL_USART3": "CONFIG_STM32_SERIAL_USART3",
            "SERIAL_USART3_ALT_PD9_PD8": "CONFIG_STM32_SERIAL_USART3_ALT_PD9_PD8",
            "SERIAL_USART4": "CONFIG_STM32_SERIAL_UART4",
            "CANBUS_PA11_PA12": "CONFIG_STM32_CANBUS_PA11_PA12",
            "CANBUS_PA11_PA12_REMAP": "CONFIG_STM32_CANBUS_PA11_PA12_REMAP",
            "CANBUS_PB8_PB9": "CONFIG_STM32_MMENU_CANBUS_PB8_PB9",
            "CANBUS_PI9_PH13": "CONFIG_STM32_MMENU_CANBUS_PI9_PH13",
            "CANBUS_PB5_PB6": "CONFIG_STM32_MMENU_CANBUS_PB5_PB6",
            "CANBUS_PB12_PB13": "CONFIG_STM32_MMENU_CANBUS_PB12_PB13",
            "CANBUS_PD0_PD1": "CONFIG_STM32_MMENU_CANBUS_PD0_PD1",
        }
        for raw, symbol in raw_values.items():
            cfg = compat.adapt_qt_request(make_request(interface=raw))
            self.assertIn("%s=y" % symbol, cfg, raw)

    def test_pinned_kconfig_contains_every_mapped_symbol(self):
        archive = (REPO / "mcu_builder/sources/klipper-v0.14.0.tar.gz")
        with tarfile.open(str(archive), "r:gz") as tf:
            text = "\n".join(tf.extractfile(n).read().decode("utf-8", "replace")
                             for n in ("klipper-0.14.0/src/Kconfig",
                                       "klipper-0.14.0/src/stm32/Kconfig"))
        symbols = set()
        symbols.add("CONFIG_MACH_STM32")
        symbols.update(spec[0] for spec in profiles.STM32_MODELS.values())
        symbols.update("CONFIG_STM32_FLASH_START_" + s for s, _ in profiles.BOOTLOADER_SPECS.values())
        symbols.update(profiles.CLOCK_SYMBOLS.values())
        symbols.add("CONFIG_CLOCK_REF_FREQ")
        symbols.update(sym for sym, _ in profiles.INTERFACE_SYMBOLS.values())
        symbols.add("CONFIG_SERIAL_BAUD")
        symbols.add("CONFIG_CANBUS_FREQUENCY")
        missing = sorted(s for s in symbols if s[len("CONFIG_"):] not in text)
        self.assertEqual(missing, [])


class RejectionAndOptionsTests(unittest.TestCase):
    def test_missing_or_unknown_core_fields_are_rejected(self):
        req = make_request()
        for key in ("controller", "MCU", "Bootloader", "Clock", "Interface"):
            bad = dict(req)
            bad.pop(key)
            with self.assertRaises(compat.QtBridgeCompatError, msg=key):
                compat.adapt_qt_request_detail(bad)
        for key, value in (("MCU", "STM32F999"), ("Bootloader", "nope"),
                           ("Clock", "nope"), ("Interface", "nope"),
                           ("controller", "AVR")):
            bad = dict(req)
            bad[key] = value
            with self.assertRaises(compat.QtBridgeCompatError, msg=key):
                compat.adapt_qt_request_detail(bad)

    def test_conflicting_aliases_are_rejected(self):
        req = make_request()
        req["bootloaderOffset"] = "10000"
        req["Bootloader"] = "4000"
        with self.assertRaises(compat.QtBridgeCompatError):
            compat.adapt_qt_request_detail(req)
        req = make_request()
        req["MCU"] = "stm32f401xc"
        self.assertEqual(compat.adapt_qt_request_detail(req)["model"], "STM32F401")

    def test_low_level_fields_only_when_requested(self):
        base = make_request(interface="USB_PA11_PA12")
        cfg = compat.adapt_qt_request(base)
        self.assertIn("# CONFIG_LOW_LEVEL_OPTIONS is not set", cfg)
        self.assertNotIn("CONFIG_USB_VENDOR_ID", cfg)
        self.assertNotIn("CONFIG_INITIAL_PINS", cfg)
        req = make_request(interface="USB_PA11_PA12", extraOptions=True,
                           GPIO_pins="PA0,PA1", USB_vendor_ID="0x1d50",
                           USB_device_ID="0x614e", USB_serial_number="ABC123",
                           usbSerialNumberChip=False)
        cfg = compat.adapt_qt_request(req)
        self.assertIn("CONFIG_LOW_LEVEL_OPTIONS=y", cfg)
        self.assertIn("CONFIG_USB_VENDOR_ID=0x1d50", cfg)
        self.assertIn("CONFIG_USB_DEVICE_ID=0x614e", cfg)
        self.assertIn("CONFIG_INITIAL_PINS=\"PA0,PA1\"", cfg)
        self.assertIn("# CONFIG_USB_SERIAL_NUMBER_CHIPID is not set", cfg)
        self.assertIn("CONFIG_USB_SERIAL_NUMBER=\"ABC123\"", cfg)

    def test_baud_can_and_low_level_validation(self):
        cfg = compat.adapt_qt_request(make_request(
            interface="SERIAL_USART1", Baud_rate="115200"))
        self.assertIn("CONFIG_SERIAL_BAUD=115200", cfg)
        cfg = compat.adapt_qt_request(make_request(
            interface="CANBUS_PA11_PA12", CAN_bus_speed="500000"))
        self.assertIn("CONFIG_CANBUS_FREQUENCY=500000", cfg)
        with self.assertRaises(compat.QtBridgeCompatError):
            compat.adapt_qt_request(make_request(Baud_rate="nope"))
        with self.assertRaises(compat.QtBridgeCompatError):
            compat.adapt_qt_request(make_request(extraOptions=True,
                                                 GPIO_pins="PA0\nINJECT"))
        with self.assertRaises(compat.QtBridgeCompatError):
            compat.adapt_qt_request(make_request(extraOptions="yes"))
        with self.assertRaises(compat.QtBridgeCompatError):
            compat.adapt_qt_request(make_request(extraOptions=True, DISABLE_SWD=True))
        self.assertIn("CONFIG_STM32F103GD_DISABLE_SWD=y",
                      compat.adapt_qt_request(make_request(model="STM32F103",
                                                           bootloader="No bootloader",
                                                           extraOptions=True,
                                                           DISABLE_SWD=True)))


if __name__ == "__main__":
    unittest.main()
