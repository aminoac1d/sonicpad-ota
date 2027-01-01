#!/usr/bin/env python3
"""Build and validate a standalone Allwinner IMAGEWTY v3 PhoenixSuit IMG.

The RC6 image starts from the verified official Creality 1.0.6.43.51 recovery
container and replaces only the boot, boot-package, rootfs and environment
payloads.  All other segments and the partition/download map remain
byte-identical to the official template.  No device, USB or network is used.

The container was verified against the published IMAGEWTY v3 layout:
  * 0x400-byte main header, 1024-byte file headers starting at 0x400;
  * each file header stores stored/original lengths and an absolute offset;
  * stored lengths are 16-byte aligned; the next file starts at the next
    1024-byte boundary, with 0xCD fill between files;
  * the file is padded with 0xCD to a 4096-byte boundary;
  * each V*.fex is the 32-bit little-endian sum of 32-bit LE words in the
    preceding matching payload (zero-padded to four bytes);
  * env.fex stores CRC32(payload[5:]) at bytes 0..3, a 0x01 flag at byte 4,
    then a NUL-separated key=value environment.
"""
import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import time
import zlib


MAGIC = b"IMAGEWTY"
MAIN_HEADER_SIZE = 0x400
FILE_HEADERS_START = 0x400
ENTRY_HEADER_SIZE = 1024
ENTRY_ALIGNMENT = 1024
DATA_ALIGNMENT = 16
EOF_ALIGNMENT = 4096
GAP_FILL = b"\xcd"
HEADER_VERSION = 0x300
HEADER_SIZE = 96

OFFICIAL_TEMPLATE_SHA256 = (
    "d9247da6653d2f2e5af3082d65d5a88d24b6ef8e07ce63f5a11f0d0de924cef7"
)
OFFICIAL_TEMPLATE_BYTES = 921485312
OFFICIAL_KERNEL_SHA256 = (
    "f2c44754c5ebe646f490d2084596ad8ce757bedaa8e83b33735e809fd91f54f9"
)
OFFICIAL_UBOOT_SHA256 = (
    "75cafea0a6ad175bbda7cf9521634460adc5a3dee107f91dfba4e780f6fa4b8e"
)
ROOTFS_PARTITION_BYTES = 512 * 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _align_up(value, alignment):
    return (value + alignment - 1) // alignment * alignment


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_range(path, offset, length):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        f.seek(offset)
        remain = length
        while remain:
            chunk = f.read(min(1 << 20, remain))
            require(bool(chunk), "unexpected EOF hashing range")
            h.update(chunk)
            remain -= len(chunk)
    return h.hexdigest()


def _all_byte(path, offset, length, value):
    if length == 0:
        return True
    with open(path, "rb") as f:
        f.seek(offset)
        remain = length
        while remain:
            chunk = f.read(min(1 << 20, remain))
            if len(chunk) != min(1 << 20, remain) or any(b != value for b in chunk):
                return False
            remain -= len(chunk)
    return True


def _vsum_bytes(data):
    pad = (-len(data)) % 4
    if pad:
        data += b"\x00" * pad
    return sum(struct.unpack("<%dI" % (len(data) // 4), data)) & 0xFFFFFFFF


def _vsum_file(path, offset, length):
    total = 0
    carry = b""
    with open(path, "rb") as f:
        f.seek(offset)
        remain = length
        while remain:
            chunk = f.read(min(1 << 20, remain))
            require(bool(chunk), "unexpected EOF computing V checksum")
            remain -= len(chunk)
            chunk = carry + chunk
            whole = len(chunk) // 4 * 4
            if whole:
                total = (total + sum(struct.unpack(
                    "<%dI" % (whole // 4), chunk[:whole]))) & 0xFFFFFFFF
            carry = chunk[whole:]
    if carry:
        total = (total + _vsum_bytes(carry)) & 0xFFFFFFFF
    return total


def _read_env(data):
    require(len(data) >= 5 and data[4] == 1, "unexpected U-Boot env header")
    stored_crc = struct.unpack_from("<I", data, 0)[0]
    calc_crc = zlib.crc32(data[5:]) & 0xFFFFFFFF
    require(stored_crc == calc_crc, "U-Boot env CRC mismatch")
    text_end = max((i for i, b in enumerate(data) if b), default=-1) + 1
    require(text_end > 5, "U-Boot env text missing")
    raw = data[5:text_end]
    items = [item for item in raw.split(b"\x00") if item]
    require(items, "U-Boot env has no variables")
    pairs = {}
    for item in items:
        require(b"=" in item, "malformed U-Boot env variable")
        key, value = item.split(b"=", 1)
        pairs[key] = value
    return items, pairs


def rewrite_env(data, version):
    """Return the same-length env payload with swu_version/CRC updated."""
    version_bytes = version.encode("ascii")
    require(re.fullmatch(r"[0-9A-Za-z._-]+", version), "invalid version label")
    items, pairs = _read_env(data)
    require(b"swu_version" in pairs, "U-Boot env has no swu_version")
    require(pairs.get(b"boot_partition") == b"bootA" and
            pairs.get(b"root_partition") == b"rootfsA" and
            (b"mmc_root" not in pairs or pairs.get(b"mmc_root") == b"/dev/mmcblk0p7"),
            "template bootenv does not select slot A/rootfsA")
    require(data.count(b"swu_version=") == 1,
            "U-Boot env must contain exactly one swu_version")
    new_items = []
    for item in items:
        if item.startswith(b"swu_version="):
            new_items.append(b"swu_version=" + version_bytes)
        else:
            new_items.append(item)
    new_text = b"\x00".join(new_items) + b"\x00\x00"
    require(len(new_text) <= len(data) - 5, "updated U-Boot env is too large")
    out = bytearray(len(data))
    out[:5] = data[:5]
    out[5:5 + len(new_text)] = new_text
    struct.pack_into("<I", out, 0, zlib.crc32(out[5:]) & 0xFFFFFFFF)
    return bytes(out)


@dataclass(frozen=True)
class ImageEntry:
    index: int
    name: str
    maintype: str
    subtype: str
    stored: int
    original: int
    offset: int
    filename_length: int
    header_size: int
    raw_header: bytes


@dataclass(frozen=True)
class ImageInfo:
    path: Path
    size: int
    header_raw: bytes
    header: dict
    entries: tuple
    data_start: int

    def by_name(self, name):
        return [e for e in self.entries if e.name == name]

    def one(self, name):
        found = self.by_name(name)
        require(len(found) == 1, "expected one %s segment, got %d" % (name, len(found)))
        return found[0]


def _unpack_header(raw):
    require(len(raw) == MAIN_HEADER_SIZE and raw[:8] == MAGIC,
            "not an IMAGEWTY image")
    vals = struct.unpack_from("<15I", raw, 8)
    names = ("header_version", "header_size", "base_ram", "format_version",
             "total_image_size", "header_size_aligned", "file_header_length",
             "usb_product_id", "usb_vendor_id", "hardware_id", "firmware_id",
             "unknown1", "unknown2", "num_files", "unknown3")
    return dict(zip(names, vals))


def read_image(path):
    path = Path(path).resolve()
    require(path.is_file(), "IMG missing: %s" % path)
    size = path.stat().st_size
    require(size >= MAIN_HEADER_SIZE, "IMG shorter than main header")
    with open(path, "rb") as f:
        header_raw = f.read(MAIN_HEADER_SIZE)
        header = _unpack_header(header_raw)
        require(header["header_version"] == HEADER_VERSION,
                "unsupported IMAGEWTY header version: %r" % header["header_version"])
        require(header["header_size"] == HEADER_SIZE,
                "unexpected IMAGEWTY header size: %r" % header["header_size"])
        require(header["file_header_length"] == ENTRY_HEADER_SIZE,
                "unexpected IMAGEWTY file header length: %r" %
                header["file_header_length"])
        require(1 <= header["num_files"] <= 10000,
                "invalid IMAGEWTY file count: %r" % header["num_files"])
        entries = []
        for i in range(header["num_files"]):
            f.seek(FILE_HEADERS_START + i * header["file_header_length"])
            raw = f.read(header["file_header_length"])
            require(len(raw) == header["file_header_length"],
                    "truncated IMAGEWTY file header %d" % i)
            flen, hsize = struct.unpack_from("<II", raw, 0)
            require(1 <= flen <= 256, "invalid filename length in entry %d" % i)
            require(hsize == header["file_header_length"],
                    "entry %d header length mismatch" % i)
            raw_name = raw[36:36 + flen].split(b"\x00", 1)[0]
            require(raw_name and b"/" not in raw_name and b"\\" not in raw_name,
                    "unsafe/empty IMAGEWTY filename in entry %d" % i)
            name = raw_name.decode("ascii")
            maintype = raw[8:16].split(b"\x00", 1)[0].decode("ascii", "replace")
            subtype = raw[16:32].split(b"\x00", 1)[0].decode("ascii", "replace")
            stored, _pad1, original, _pad2, offset = struct.unpack_from(
                "<IIIII", raw, 292)
            entries.append(ImageEntry(
                index=i, name=name, maintype=maintype, subtype=subtype,
                stored=stored, original=original, offset=offset,
                filename_length=flen, header_size=hsize, raw_header=raw))
    data_start = FILE_HEADERS_START + header["num_files"] * header["file_header_length"]
    return ImageInfo(path=path, size=size, header_raw=header_raw, header=header,
                     entries=tuple(entries), data_start=data_start)


def _v_target(info, v_index):
    entry = info.entries[v_index]
    require(entry.name.startswith("V") and entry.name.endswith(".fex") and
            len(entry.name) > 5, "not a V checksum entry: " + entry.name)
    target_name = entry.name[1:]
    occurrence = sum(1 for e in info.entries[:v_index + 1]
                     if e.name == entry.name)
    targets = [e for e in info.entries if e.name == target_name]
    require(occurrence <= len(targets),
            "V entry %s has no matching payload" % entry.name)
    target = targets[occurrence - 1]
    require(target.index < v_index,
            "V entry %s precedes its payload" % entry.name)
    return target


def verify_layout(info):
    """Validate container boundaries, padding, V checksums and env CRCs."""
    header = info.header
    require(header["total_image_size"] == info.size,
            "total_image_size != physical file size")
    require(info.data_start == info.entries[0].offset,
            "first segment does not start after entry table")
    v_checked = 0
    env_checked = 0
    for i, entry in enumerate(info.entries):
        require(entry.stored == _align_up(entry.original, DATA_ALIGNMENT),
                "entry %d stored length is not 16-byte aligned" % i)
        require(entry.offset >= info.data_start and
                entry.offset % ENTRY_ALIGNMENT == 0,
                "entry %d offset is not 1024-byte aligned" % i)
        require(entry.offset + entry.stored <= info.size,
                "entry %d exceeds image bounds" % i)
        if i:
            prev = info.entries[i - 1]
            prev_end = prev.offset + prev.stored
            require(entry.offset == _align_up(prev_end, ENTRY_ALIGNMENT),
                    "entry %d is not at the next 1024-byte boundary" % i)
            gap = entry.offset - prev_end
            require(_all_byte(info.path, prev_end, gap, 0xCD),
                    "entry %d gap is not 0xCD-filled" % i)
        pad = entry.stored - entry.original
        require(_all_byte(info.path, entry.offset + entry.original, pad, 0),
                "entry %d payload padding is not zero-filled" % i)
        if (entry.name.startswith("V") and entry.name.endswith(".fex")
                and len(entry.name) > 5):
            require(entry.original == 4 and entry.stored == 16,
                    "unexpected V file geometry: " + entry.name)
            target = _v_target(info, i)
            expected = _vsum_file(info.path, target.offset, target.original)
            with open(info.path, "rb") as f:
                f.seek(entry.offset)
                stored = struct.unpack("<I", f.read(4))[0]
            require(stored == expected,
                    "V checksum mismatch for %s: %08x != %08x" %
                    (entry.name, stored, expected))
            v_checked += 1
        if entry.name == "env.fex":
            with open(info.path, "rb") as f:
                f.seek(entry.offset)
                env = f.read(entry.original)
            _read_env(env)
            env_checked += 1
    last = info.entries[-1]
    last_end = last.offset + last.stored
    require(_align_up(last_end, EOF_ALIGNMENT) == info.size,
            "image length is not the aligned final segment end")
    require(_all_byte(info.path, last_end, info.size - last_end, 0xCD),
            "EOF padding is not 0xCD-filled")
    return {
        "entries": len(info.entries),
        "v_checksums_valid": v_checked,
        "env_crc_valid": env_checked,
        "gap_fill": "0xCD",
        "entry_alignment": ENTRY_ALIGNMENT,
        "eof_alignment": EOF_ALIGNMENT,
    }


def _entry_sha256(path, entry):
    return _sha256_range(path, entry.offset, entry.original)


def _copy_payload_with_sum(src, src_offset, length, dst):
    total = 0
    carry = b""
    with open(src, "rb") as f:
        f.seek(src_offset)
        remain = length
        while remain:
            chunk = f.read(min(1 << 20, remain))
            require(bool(chunk), "unexpected EOF copying %s" % src)
            dst.write(chunk)
            remain -= len(chunk)
            chunk = carry + chunk
            whole = len(chunk) // 4 * 4
            if whole:
                total = (total + sum(struct.unpack(
                    "<%dI" % (whole // 4), chunk[:whole]))) & 0xFFFFFFFF
            carry = chunk[whole:]
    if carry:
        total = (total + _vsum_bytes(carry)) & 0xFFFFFFFF
    return total


def _write_bytes_and_sum(data, dst):
    dst.write(data)
    return _vsum_bytes(data)


def _validate_inputs(template, kernel, uboot, rootfs, enforce_pins):
    if enforce_pins:
        require(template.stat().st_size == OFFICIAL_TEMPLATE_BYTES and
                _sha256_file(template) == OFFICIAL_TEMPLATE_SHA256,
                "official Creality recovery template hash/size mismatch")
        require(_sha256_file(kernel) == OFFICIAL_KERNEL_SHA256,
                "official 54.20 kernel hash mismatch")
        require(_sha256_file(uboot) == OFFICIAL_UBOOT_SHA256,
                "official 54.20 uboot hash mismatch")
    for label, path in (("kernel", kernel), ("uboot", uboot), ("rootfs", rootfs)):
        require(path.is_file() and path.stat().st_size > 0,
                "%s input missing/empty: %s" % (label, path))
    require(rootfs.stat().st_size <= ROOTFS_PARTITION_BYTES,
            "rootfs exceeds 512 MiB partition limit")
    with open(rootfs, "rb") as f:
        require(f.read(4) == b"hsqs", "rootfs input is not a SquashFS image")


def _plan_entries(info, kernel, uboot, rootfs, env_data):
    """Return mutable per-entry plan dicts with new size and offsets."""
    plans = []
    for entry in info.entries:
        if entry.name == "boot.fex":
            source, source_offset, length = kernel, 0, kernel.stat().st_size
        elif entry.name == "rootfs.fex":
            source, source_offset, length = rootfs, 0, rootfs.stat().st_size
        elif entry.name == "boot_package.fex":
            source, source_offset, length = uboot, 0, uboot.stat().st_size
        elif entry.name == "env.fex":
            source, source_offset, length = None, 0, len(env_data)
        elif entry.name.startswith("V") and entry.name.endswith(".fex"):
            source, source_offset, length = None, 0, 4
        else:
            source, source_offset, length = info.path, entry.offset, entry.original
        stored = _align_up(length, DATA_ALIGNMENT)
        plans.append({
            "entry": entry, "name": entry.name, "source": source,
            "source_offset": source_offset, "original": length,
            "stored": stored, "offset": 0,
        })
    offset = info.data_start
    for plan in plans:
        plan["offset"] = offset
        offset = _align_up(offset + plan["stored"], ENTRY_ALIGNMENT)
    total_size = _align_up(offset, EOF_ALIGNMENT)
    return plans, total_size


def _make_header(raw_header, total_size):
    out = bytearray(raw_header)
    struct.pack_into("<I", out, 0x18, total_size)
    return bytes(out)


def _make_entry_header(raw, stored, original, offset):
    out = bytearray(raw)
    struct.pack_into("<I", out, 0x124, stored)
    struct.pack_into("<I", out, 0x12C, original)
    struct.pack_into("<I", out, 0x134, offset)
    return bytes(out)


def _write_image(info, plans, total_size, env_data, out_path):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".rc6-img-", suffix=".tmp",
                                    dir=str(out_path.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with open(tmp, "wb") as f:
            f.write(_make_header(info.header_raw, total_size))
            for plan in plans:
                e = plan["entry"]
                f.seek(FILE_HEADERS_START + e.index * info.header["file_header_length"])
                f.write(_make_entry_header(
                    e.raw_header, plan["stored"], plan["original"], plan["offset"]))
            sums = {}
            previous_end = info.data_start
            for plan in plans:
                entry = plan["entry"]
                if plan["offset"] > previous_end:
                    f.seek(previous_end)
                    f.write(GAP_FILL * (plan["offset"] - previous_end))
                f.seek(plan["offset"])
                if plan["source"] is None and entry.name == "env.fex":
                    value = _write_bytes_and_sum(env_data, f)
                    sums[entry.name] = value
                elif entry.name.startswith("V") and entry.name.endswith(".fex"):
                    target_name = entry.name[1:]
                    require(target_name in sums,
                            "V entry %s has no preceding payload" % entry.name)
                    payload = struct.pack("<I", sums[target_name]) + b"\x00" * 12
                    f.write(payload)
                else:
                    value = _copy_payload_with_sum(
                        plan["source"], plan["source_offset"],
                        plan["original"], f)
                    sums[entry.name] = value
                pad = plan["stored"] - plan["original"]
                if pad:
                    f.write(b"\x00" * pad)
                previous_end = plan["offset"] + plan["stored"]
            if total_size > previous_end:
                f.seek(previous_end)
                f.write(GAP_FILL * (total_size - previous_end))
            f.truncate(total_size)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, out_path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def verify_release_image(out_path, template_info, kernel, uboot, rootfs,
                         env_expected, version):
    out_info = read_image(out_path)
    layout = verify_layout(out_info)
    require(len(out_info.entries) == len(template_info.entries),
            "output entry count differs from template")
    require([e.name for e in out_info.entries] ==
            [e.name for e in template_info.entries],
            "output entry names/order differ from template")
    kernel_sha = _sha256_file(kernel)
    uboot_sha = _sha256_file(uboot)
    rootfs_sha = _sha256_file(rootfs)
    env_sha = hashlib.sha256(env_expected).hexdigest()
    changed = {"boot.fex": kernel_sha, "rootfs.fex": rootfs_sha,
               "boot_package.fex": uboot_sha, "env.fex": env_sha}
    seen = {k: 0 for k in changed}
    unchanged = 0
    for out_e, tpl_e in zip(out_info.entries, template_info.entries):
        if out_e.name in changed:
            seen[out_e.name] += 1
            require(_entry_sha256(out_path, out_e) == changed[out_e.name],
                    "replacement hash mismatch for %s" % out_e.name)
        elif not (out_e.name.startswith("V") and out_e.name.endswith(".fex")):
            require(_entry_sha256(out_path, out_e) ==
                    _entry_sha256(template_info.path, tpl_e),
                    "unexpected change in immutable segment %s" % out_e.name)
            unchanged += 1
    require(seen == {"boot.fex": 2, "rootfs.fex": 2,
                     "boot_package.fex": 1, "env.fex": 2},
            "unexpected replacement occurrence counts: %r" % seen)
    for env_entry in out_info.by_name("env.fex"):
        with open(out_path, "rb") as f:
            f.seek(env_entry.offset)
            _, pairs = _read_env(f.read(env_entry.original))
        require(pairs.get(b"swu_version") == version.encode("ascii"),
                "output env version does not match target")
        require(pairs.get(b"boot_partition") == b"bootA" and
                pairs.get(b"root_partition") == b"rootfsA" and
                (b"mmc_root" not in pairs or pairs.get(b"mmc_root") == b"/dev/mmcblk0p7"),
                "output env no longer boots slot A/rootfsA")
    layout["changed_counts"] = seen
    layout["immutable_segments_verified"] = unchanged
    layout["rootfs_bytes"] = rootfs.stat().st_size
    layout["rootfs_partition_limit_bytes"] = ROOTFS_PARTITION_BYTES
    layout["rootfs_fits_partition"] = (
        rootfs.stat().st_size <= ROOTFS_PARTITION_BYTES)
    return layout


def build_image(template_path, kernel_path, uboot_path, rootfs_path, out_path,
                version, manifest_path=None, force=False, enforce_pins=True):
    template_path = Path(template_path).resolve()
    kernel_path = Path(kernel_path).resolve()
    uboot_path = Path(uboot_path).resolve()
    rootfs_path = Path(rootfs_path).resolve()
    out_path = Path(out_path).resolve()
    _validate_inputs(template_path, kernel_path, uboot_path, rootfs_path,
                     enforce_pins)
    require(re.fullmatch(r"[0-9A-Za-z._-]+", version), "invalid version label")
    template_info = read_image(template_path)
    verify_layout(template_info)
    names = [e.name for e in template_info.entries]
    require(names.count("boot.fex") == 2 and names.count("rootfs.fex") == 2 and
            names.count("env.fex") == 2 and names.count("boot_package.fex") == 1,
            "template substitution coverage is unexpected")
    if out_path.exists() and not force:
        raise ValueError("IMG output exists; use force: %s" % out_path)
    require(out_path not in {template_path, kernel_path, uboot_path, rootfs_path},
            "output must not overwrite an input")

    env_entry = template_info.by_name("env.fex")[0]
    with open(template_path, "rb") as f:
        f.seek(env_entry.offset)
        old_env = f.read(env_entry.original)
    new_env = rewrite_env(old_env, version)
    plans, total_size = _plan_entries(
        template_info, kernel_path, uboot_path, rootfs_path, new_env)
    _write_image(template_info, plans, total_size, new_env, out_path)
    validation = verify_release_image(
        out_path, template_info, kernel_path, uboot_path, rootfs_path, new_env,
        version)
    manifest = {
        "schema": ("sonicpad-phase3q-phoenix-img/1" if version.endswith(".30")
                   else ("sonicpad-phase3o-phoenix-img/1" if version.endswith(".29")
                   else ("sonicpad-phase3n-phoenix-img/1" if version.endswith(".28")
                   else ("sonicpad-phase3i-phoenix-img/1"
                         if version.endswith(".27")
                         else "sonicpad-phase3h-phoenix-img/1")))),
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "version": version,
        "scope": "offline standalone PhoenixSuit/IMAGEWTY v3 recovery image; not physically flashed",
        "image": {
            "path": str(out_path), "bytes": out_path.stat().st_size,
            "sha256": _sha256_file(out_path),
        },
        "template": {
            "path": str(template_path), "bytes": template_info.size,
            "sha256": _sha256_file(template_path),
            "header_version": "0x%x" % template_info.header["header_version"],
            "entry_count": len(template_info.entries),
        },
        "inputs": {
            "kernel": {"path": str(kernel_path), "bytes": kernel_path.stat().st_size,
                       "sha256": _sha256_file(kernel_path)},
            "uboot": {"path": str(uboot_path), "bytes": uboot_path.stat().st_size,
                      "sha256": _sha256_file(uboot_path)},
            "rootfs": {"path": str(rootfs_path), "bytes": rootfs_path.stat().st_size,
                       "sha256": _sha256_file(rootfs_path)},
            "env": {"sha256": hashlib.sha256(new_env).hexdigest(),
                    "swu_version": version},
        },
        "replaced": ["both boot.fex", "both rootfs.fex", "boot_package.fex",
                     "both env.fex", "both Vboot.fex", "both Vrootfs.fex",
                     "both Venv.fex"],
        "slot_effects": {
            "schema": "sonicpad-phoenix-img-slot-effects/1",
            "boots_slot": "A",
            "active_root_after": "mmcblk0p7",
            "overwrites_slots": ["A", "B"],
            "overwrites": ["both boot.fex", "both rootfs.fex", "boot_package.fex",
                           "both env.fex"],
            "preserves_previous_project_release_slot": False,
            "rollback_slot": None,
            "automatic_boot_fallback": False,
            "note": ("standalone factory/recovery image; overwrites both slots and "
                     "boots slot A. It is not a rollback-preserving update and "
                     "does not retain legacy V1.11.04."),
        },
        "immutable_segments": (
            "All other 26 payload entries are byte-identical to the official "
            "recovery template (including sys_config, dtb, boot0, u-boot.fex, "
            "partition tables, dlinfo.fex and boot-resource); the 8 V*.fex "
            "checksums are recalculated over their matching payloads."
        ),
        "validation": validation,
    }
    if manifest_path:
        manifest_path = Path(manifest_path).resolve()
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--template", type=Path, required=True,
                    help="official Creality 1.0.6.43.51 PhoenixSuit recovery IMG")
    ap.add_argument("--kernel", type=Path, required=True,
                    help="official 54.20 SWU kernel")
    ap.add_argument("--uboot", type=Path, required=True,
                    help="official 54.20 SWU uboot (sunxi boot package)")
    ap.add_argument("--rootfs", type=Path, required=True,
                    help="RC6 SquashFS (also used inside the USB SWU)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--version", required=True,
                    help="SWU version, e.g. 1.0.6.54.26")
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    manifest = build_image(
        args.template, args.kernel, args.uboot, args.rootfs, args.out,
        args.version, manifest_path=args.manifest, force=args.force,
        enforce_pins=True)
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
