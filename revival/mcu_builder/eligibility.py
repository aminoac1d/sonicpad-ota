"""Board-specific physical-flash eligibility.

Structural validity of a firmware image, matching a known board profile, and
actual hardware validation are deliberately separate decisions. A crystal value
alone never makes an arbitrary MCU configuration eligible for physical flash.
"""
from .constants import PINNED_SOURCE_VERSION, PINNED_SOURCE_COMMIT, PINNED_SOURCE_SHA256


BOARD_PROFILES = [
    {
        "board_id": "ender3_s1_plus_cr_fdm_v24s1_301_stm32f401_64k",
        "name": "Creality Ender-3 S1 Plus (CR-FDM-V24S1-301)",
        "motherboard": "CR-FDM-V24S1-301",
        "mcu_model": "STM32F401",
        "mcu_variant": "stm32f401xc",
        "flash_base": 0x08000000,
        "flash_size": 0x40000,
        "ram_start": 0x20000000,
        "ram_size": 0x10000,
        "bootloader_offset": 0x10000,
        "clock_ref": "8 MHz crystal",
        "clock_ref_freq": 8000000,
        "interface_label": "Serial (on USART1 PA10/PA9)",
        "interface_pins": "PA10/PA9",
        "interface_kind": "serial",
        "baud": 250000,
        "low_level_options": False,
        "source_version": PINNED_SOURCE_VERSION,
        "source_commit": PINNED_SOURCE_COMMIT,
        "source_archive_sha256": PINNED_SOURCE_SHA256,
        "evidence": [
            "CrealityOfficial/Ender-3S1 F401 board variant HSE_VALUE=8000000U at commit b77d06db5a57a8b7743c7ccc76bdf714e244cf6a",
            "Official SonicPad STM32F401 prebuilt firmware PLLCFGR=0x07412A04 decodes uniquely to 8 MHz HSE",
            "Official/current Ender-3 S1 Plus printer config: STM32F401, 64 KiB bootloader, USART1 PA10/PA9, 250000 baud",
        ],
    },
]


def evaluate_eligibility(profile, facts, structural_valid, effective_config_valid,
                         source_version, source_commit, source_archive_sha256):
    """Return separated structural/profile/hardware eligibility facts."""
    structural = bool(structural_valid and effective_config_valid)
    mismatches = []
    matched = None
    for board in BOARD_PROFILES:
        if board["mcu_variant"] != profile.get("mcu"):
            continue
        checks = [
            ("flash_size", board["flash_size"], facts.get("flash_size")),
            ("flash_base", board["flash_base"], profile.get("flash_base")),
            ("ram_start", board["ram_start"], facts.get("ram_start")),
            ("ram_size", board["ram_size"], facts.get("ram_size")),
            ("bootloader_offset", board["bootloader_offset"], facts["bootloader"]["offset"]),
            ("clock_ref", board["clock_ref"], facts["clock"]["label"]),
            ("interface_label", board["interface_label"], facts["interface"]["label"]),
            ("interface_kind", board["interface_kind"], facts["interface"]["kind"]),
            ("baud", board["baud"], facts["interface"].get("baud")),
            ("low_level_options", board["low_level_options"], facts.get("low_level_options")),
            ("source_version", board["source_version"], source_version),
            ("source_commit", board["source_commit"], source_commit),
            ("source_archive_sha256", board["source_archive_sha256"], source_archive_sha256),
        ]
        bad = [{"field": field, "expected": expected, "actual": actual}
               for field, expected, actual in checks if expected != actual]
        if not bad:
            matched = board
            break
        mismatches.append({"board_id": board["board_id"], "mismatches": bad})

    board_matched = matched is not None
    # This is a lab/offline build record. No physical hardware validation has
    # been performed; it stays a separate false fact until an approved test.
    actual_hardware_validated = False
    physical_flash_eligible = bool(structural and board_matched)
    if not structural:
        reason = "firmware structure or effective configuration is not valid"
    elif not board_matched:
        reason = "no verified board-specific profile matches this build"
    else:
        reason = "structure and verified board-specific profile match; actual hardware validation remains separate"
    return {
        "structural_binary_valid": bool(structural_valid),
        "effective_config_valid": bool(effective_config_valid),
        "structural_valid": structural,
        "known_board_profile_matched": board_matched,
        "known_board_profile_id": matched["board_id"] if matched else None,
        "known_board_profile_name": matched["name"] if matched else None,
        "known_board_mismatches": mismatches,
        "actual_hardware_validated": actual_hardware_validated,
        "physical_flash_eligible": physical_flash_eligible,
        "reason": reason,
    }
