"""Pure-Python ELF/bin structure checks for MCU firmware artifacts.

The target builder environment may not have readelf, so these checks do not
depend on host binutils. They verify the ELF architecture/entry/flash offset,
the ARM vector table and the raw binary size limit.
"""
import struct


class ElfError(Exception):
    pass


def _u(data, off, fmt):
    return struct.unpack_from(fmt, data, off)[0]


def read_elf(path):
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 52 or data[:4] != b"\x7fELF":
        raise ElfError("not an ELF file")
    ei_class = data[4]
    ei_data = data[5]
    if ei_class not in (1, 2):
        raise ElfError("unsupported ELF class")
    if ei_data not in (1, 2):
        raise ElfError("unsupported ELF endian")
    endian = "<" if ei_data == 1 else ">"
    is64 = ei_class == 2
    if is64:
        e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags, e_ehsize, e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack_from(
            endian + "HHIQQQIHHHHHH", data, 16)
    else:
        e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags, e_ehsize, e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack_from(
            endian + "HHIIIIIHHHHHH", data, 16)
    sections = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        if off + e_shentsize > len(data):
            raise ElfError("truncated section table")
        if is64:
            sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size, sh_link, sh_info, sh_addralign, sh_entsize = struct.unpack_from(
                endian + "IIQQQQIIQQ", data, off)
        else:
            sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size, sh_link, sh_info, sh_addralign, sh_entsize = struct.unpack_from(
                endian + "IIIIIIIIII", data, off)
        sections.append({
            "index": i, "name_off": sh_name, "type": sh_type,
            "flags": sh_flags, "addr": sh_addr, "offset": sh_offset,
            "size": sh_size, "link": sh_link, "info": sh_info,
            "align": sh_addralign, "entsize": sh_entsize,
        })
    if e_shstrndx < len(sections):
        st = sections[e_shstrndx]
        if st["offset"] + st["size"] <= len(data):
            strtab = data[st["offset"]:st["offset"] + st["size"]]
            for s in sections:
                start = s["name_off"]
                end = strtab.find(b"\0", start)
                s["name"] = strtab[start:end].decode("ascii", "replace") if end >= 0 else ""
    return {
        "class": ei_class, "endian": "little" if ei_data == 1 else "big",
        "is64": is64, "type": e_type, "machine": e_machine,
        "entry": e_entry, "sections": sections, "size": len(data),
    }


def _section(elf, name):
    for s in elf["sections"]:
        if s.get("name") == name:
            return s
    return None


def validate_firmware(profile, elf_path, bin_path):
    """Validate an STM32/ARM or AVR firmware pair and return facts."""
    elf = read_elf(elf_path)
    image = None
    if bin_path is not None:
        with open(bin_path, "rb") as f:
            image = f.read()
        if not image:
            raise ElfError("empty firmware binary")
    family = profile.get("machine")
    if family == "arm":
        if elf["class"] != 1 or elf["endian"] != "little":
            raise ElfError("expected a 32-bit little-endian ARM ELF")
        if elf["machine"] != 40:
            raise ElfError("ELF machine is not ARM")
        offset = profile["bootloader_offset"]
        app_addr = profile["flash_base"] + offset
        text = _section(elf, ".text")
        if text is None:
            raise ElfError("ELF has no .text section")
        expected_text_addr = profile["flash_base"] if profile.get("family") == "RP2040" else app_addr
        if text["addr"] != expected_text_addr:
            raise ElfError(".text address 0x%x does not match expected 0x%x" % (text["addr"], expected_text_addr))
        allowed_entries = (profile["flash_base"], app_addr) if profile.get("family") == "RP2040" else (app_addr,)
        if elf["entry"] not in allowed_entries:
            raise ElfError("ELF entry 0x%x does not match allowed %s" %
                           (elf["entry"], ", ".join("0x%x" % x for x in allowed_entries)))
        # Klipper's generic armcm linker places the application at
        # CONFIG_FLASH_APPLICATION_ADDRESS with LENGTH=CONFIG_FLASH_SIZE.  On
        # STM32F103, FLASH_SIZE (0x10000) is the application-region length, not
        # the total physical part capacity (F103xE has 512KiB).  Enforce both
        # the upstream linker region and the physical flash boundary.
        app_limit = profile.get("app_flash_size", profile["flash_size"])
        physical = profile.get("physical_flash_size", profile["flash_size"])
        available = physical - offset
        limit = app_limit if available >= app_limit else max(0, available)
        if image is not None:
            if len(image) > limit:
                raise ElfError("binary size %d exceeds flash limit %d" % (len(image), limit))
            if len(image) < 8:
                raise ElfError("ARM image too short for vector table")
            sp, reset = struct.unpack_from("<II", image, 0)
            ram_start = profile["ram_start"]
            ram_end = ram_start + profile["ram_size"]
            if not (ram_start <= sp <= ram_end):
                raise ElfError("vector-table SP 0x%x outside RAM" % sp)
            if not (app_addr <= reset < app_addr + limit):
                raise ElfError("vector-table reset 0x%x outside application flash" % reset)
        else:
            sp = reset = None
        return {
            "format": "arm-elf32",
            "machine": "ARM",
            "entry": "0x%x" % elf["entry"],
            "text_addr": "0x%x" % text["addr"],
            "text_size": text["size"],
            "flash_base": "0x%x" % profile["flash_base"],
            "bootloader_offset": offset,
            "application_addr": "0x%x" % app_addr,
            "flash_limit": limit,
            "image_bytes": len(image) if image is not None else None,
            "vector_sp": "0x%x" % sp if sp is not None else None,
            "vector_reset": "0x%x" % reset if reset is not None else None,
        }
    if family == "avr":
        if elf["machine"] != 83:
            raise ElfError("ELF machine is not AVR")
        if image is not None and profile.get("flash_limit") is not None and len(image) > profile["flash_limit"]:
            raise ElfError("binary size %d exceeds flash limit %d" % (len(image), profile["flash_limit"]))
        return {
            "format": "avr-elf",
            "machine": "AVR",
            "entry": "0x%x" % elf["entry"],
            "flash_limit": profile.get("flash_limit"),
            "image_bytes": len(image) if image is not None else None,
        }
    raise ElfError("unsupported profile machine: %r" % family)
