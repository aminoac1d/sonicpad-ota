#!/usr/bin/env python3
"""Compare two Phase 2D Klipper STM32F401 builds without executing them.

The Klipper build embeds its wire-protocol identify dictionary as zlib data.
When the build is not a "clean" tool-version build, Klipper appends a
timestamp+hostname suffix to the version string; that changes the compressed
dictionary length/hash and a few pointer/literal bytes in command_identify even
when the effective configuration and toolchain are identical.

This tool decodes that dictionary from each ELF/bin, compares it with the
version field normalised, reports the differing binary regions and verifies
that the differences are confined to the identify code/data.  It also compares
effective configurations, manifests and ELF section tables.
"""
import argparse
import hashlib
import json
import struct
import zlib
from pathlib import Path

TEXT_LOAD_BASE = 0x08010000


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class ELF32:
    def __init__(self, path):
        self.data = Path(path).read_bytes()
        d = self.data
        if d[:4] != b"\x7fELF" or d[4] != 1 or d[5] != 1:
            raise ValueError("expected ELF32 little-endian: %s" % path)
        self.e_shoff = struct.unpack_from("<I", d, 0x20)[0]
        self.e_shentsize = struct.unpack_from("<H", d, 0x2e)[0]
        self.e_shnum = struct.unpack_from("<H", d, 0x30)[0]
        self.e_shstrndx = struct.unpack_from("<H", d, 0x32)[0]
        self.sections = []
        for i in range(self.e_shnum):
            off = self.e_shoff + i * self.e_shentsize
            (name, typ, flags, addr, offset, size, link, info,
             align, entsize) = struct.unpack_from("<IIIIIIIIII", d, off)
            self.sections.append(dict(index=i, name_off=name, type=typ, flags=flags,
                                      addr=addr, offset=offset, size=size,
                                      link=link, info=info, align=align,
                                      entsize=entsize))
        shstr = self.sections[self.e_shstrndx]
        self.shstrtab = d[shstr["offset"]:shstr["offset"] + shstr["size"]]
        for s in self.sections:
            s["name"] = self._cstr(self.shstrtab, s["name_off"])
        self.symbols = {}
        for s in self.sections:
            if s["type"] != 2 or not s["entsize"]:
                continue
            strtab = self.sections[s["link"]]
            strs = d[strtab["offset"]:strtab["offset"] + strtab["size"]]
            for off in range(s["offset"], s["offset"] + s["size"], s["entsize"]):
                st_name, st_value, st_size, st_info, st_other, st_shndx = \
                    struct.unpack_from("<IIIBBH", d, off)
                name = self._cstr(strs, st_name)
                if name:
                    self.symbols[name] = dict(value=st_value, size=st_size,
                                              shndx=st_shndx)

    @staticmethod
    def _cstr(blob, off):
        end = blob.find(b"\0", off)
        if end < 0:
            end = len(blob)
        return blob[off:end].decode("utf-8", "replace")

    def vma_to_offset(self, vma):
        for s in self.sections:
            if s["addr"] and s["addr"] <= vma < s["addr"] + s["size"]:
                return s["offset"] + (vma - s["addr"])
        raise ValueError("VMA 0x%x not in any section" % vma)

    def section(self, name):
        for s in self.sections:
            if s["name"] == name:
                return s
        return None

    def read_u32(self, vma):
        off = self.vma_to_offset(vma)
        return struct.unpack_from("<I", self.data, off)[0]


def load_firmware(elf_path, bin_path):
    elf = ELF32(elf_path)
    binary = Path(bin_path).read_bytes()
    text = elf.section(".text")
    if not text or text["addr"] != TEXT_LOAD_BASE:
        raise ValueError("unexpected .text base in %s" % elf_path)
    sym = elf.symbols.get("command_identify_data")
    if not sym or not sym.get("size"):
        raise ValueError("identify data symbol missing in %s" % elf_path)
    off = sym["value"] - text["addr"]
    size = sym["size"]
    if size <= 0 or off + size > len(binary):
        raise ValueError("identify data range is invalid in %s" % bin_path)
    raw = binary[off:off + size]
    try:
        decoded = zlib.decompress(raw)
    except zlib.error as exc:
        raise ValueError("identify zlib decode failed for %s: %s" % (bin_path, exc))
    data = json.loads(decoded.decode("utf-8"))
    ident = dict(symbol=sym["value"], offset=off, compressed_bytes=size,
                 raw_sha256=hashlib.sha256(raw).hexdigest(),
                 json_sha256=hashlib.sha256(decoded).hexdigest(),
                 version=data.get("version"), data=data)
    code = elf.symbols.get("command_identify.lto_priv.200")
    if not code:
        for name, v in elf.symbols.items():
            if name.startswith("command_identify."):
                code = v
                break
    return dict(elf=elf, bin=binary, bin_sha256=hashlib.sha256(binary).hexdigest(),
                bin_bytes=len(binary), identify=ident, code=code)


def ranges(numbers):
    out = []
    for n in sorted(numbers):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def compare_one(left, right, label):
    a, b = left["identify"], right["identify"]
    a_data = dict(a["data"])
    b_data = dict(b["data"])
    a_ver = a_data.pop("version", None)
    b_ver = b_data.pop("version", None)
    diff_keys = sorted(k for k in set(a_data) | set(b_data)
                       if a_data.get(k) != b_data.get(k))
    regions = ranges(i for i, (x, y) in enumerate(zip(left["bin"], right["bin"]))
                     if x != y)
    allowed = []
    for r in (left["code"], right["code"]):
        if r:
            allowed.append((r["value"] - TEXT_LOAD_BASE,
                            r["value"] - TEXT_LOAD_BASE + max(r["size"], 0x40)))
    allowed.append((a["offset"], a["offset"] + a["compressed_bytes"]))
    allowed.append((b["offset"], b["offset"] + b["compressed_bytes"]))
    unexplained = []
    for lo, hi in regions:
        if not any(lo >= a0 and hi < a1 for a0, a1 in allowed):
            unexplained.append([lo, hi])
    return {
        "label": label,
        "bin_bytes": [left["bin_bytes"], right["bin_bytes"]],
        "bin_equal": left["bin"] == right["bin"],
        "bin_sha256": [left["bin_sha256"], right["bin_sha256"]],
        "differing_bytes": sum(hi - lo + 1 for lo, hi in regions),
        "differing_regions": regions,
        "identify": {
            "symbol": [a["symbol"], b["symbol"]],
            "offset": [a["offset"], b["offset"]],
            "compressed_bytes": [a["compressed_bytes"], b["compressed_bytes"]],
            "raw_sha256": [a["raw_sha256"], b["raw_sha256"]],
            "version": [a_ver, b_ver],
            "dictionary_equal_without_version": not diff_keys,
            "differing_dictionary_keys": diff_keys,
            "uncompressed_bytes": [len(json.dumps(a_data, sort_keys=True)),
                                   len(json.dumps(b_data, sort_keys=True))],
        },
        "differences_explained_by_identify_version": not unexplained,
        "unexplained_regions": unexplained,
        "allowed_regions": allowed,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rehearsal-elf", required=True)
    ap.add_argument("--rehearsal-bin", required=True)
    ap.add_argument("--physical-elf", required=True)
    ap.add_argument("--physical-bin", required=True)
    ap.add_argument("--rehearsal-effective-config")
    ap.add_argument("--physical-effective-config")
    ap.add_argument("--rehearsal-manifest")
    ap.add_argument("--physical-manifest")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    left = load_firmware(args.rehearsal_elf, args.rehearsal_bin)
    right = load_firmware(args.physical_elf, args.physical_bin)
    report = {
        "schema": "sonicpad-phase2d-build-comparison/1",
        "rehearsal": {"elf": args.rehearsal_elf, "bin": args.rehearsal_bin},
        "physical": {"elf": args.physical_elf, "bin": args.physical_bin},
        "binaries": compare_one(left, right, "rehearsal_vs_physical"),
        "elf_sections": {},
    }
    names = sorted({s["name"] for s in left["elf"].sections} |
                   {s["name"] for s in right["elf"].sections})
    for name in names:
        a = left["elf"].section(name) or {}
        b = right["elf"].section(name) or {}
        report["elf_sections"][name] = {
            "size": [a.get("size"), b.get("size")],
            "addr": [hex(a.get("addr", 0)), hex(b.get("addr", 0))],
            "equal": (a.get("size"), a.get("addr")) == (b.get("size"), b.get("addr")),
        }
    if args.rehearsal_effective_config and args.physical_effective_config:
        ac = Path(args.rehearsal_effective_config).read_bytes()
        bc = Path(args.physical_effective_config).read_bytes()
        report["effective_config"] = {
            "sha256": [hashlib.sha256(ac).hexdigest(), hashlib.sha256(bc).hexdigest()],
            "bytes": [len(ac), len(bc)],
            "identical": ac == bc,
        }
    manifests = []
    for p in (args.rehearsal_manifest, args.physical_manifest):
        if p:
            manifests.append(json.loads(Path(p).read_text(encoding="utf-8")))
    if manifests:
        a = manifests[0]
        b = manifests[1] if len(manifests) > 1 else None
        report["manifests"] = {
            "rehearsal": {k: a.get(k) for k in ("build_id", "outputs", "validation",
                                                "effective_config", "selected", "version",
                                                "toolchain", "source", "flash_eligibility")},
        }
        if b:
            report["manifests"]["physical"] = {k: b.get(k) for k in
                ("build_id", "outputs", "validation", "effective_config", "selected",
                 "version", "toolchain", "source", "flash_eligibility")}
            report["manifests"]["comparison"] = {
                "effective_config": a.get("effective_config") == b.get("effective_config"),
                "selected": a.get("selected") == b.get("selected"),
                "toolchain": a.get("toolchain") == b.get("toolchain"),
                "validation": a.get("validation") == b.get("validation"),
                "source": a.get("source") == b.get("source"),
                "outputs": a.get("outputs") == b.get("outputs"),
            }
    Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                              encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("binaries", "effective_config") if k in report},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
