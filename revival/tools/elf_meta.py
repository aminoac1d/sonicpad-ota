#!/usr/bin/env python3
"""Offline ELF64 reader + Qt5 moc metaobject dumper for the SonicPad qt-browser.

Usage: python elf_meta.py <path-to-elf> <symbol_vaddr_hex> [--stringdata vaddr]
Prints the Qt staticMetaObject fields and decodes the uint string table so the
QML-visible method/property/signal interface can be enumerated precisely.
"""
import struct, sys

class ELF:
    def __init__(self, path):
        self.b = open(path, 'rb').read()
        e_phoff = struct.unpack_from('<Q', self.b, 0x20)[0]
        e_shoff = struct.unpack_from('<Q', self.b, 0x28)[0]
        e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack_from('<HHHHH', self.b, 0x36)
        self.segments = []
        for i in range(e_phnum):
            off = e_phoff + i * e_phentsize
            p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from('<IIQQQQQQ', self.b, off)
            self.segments.append((p_type, p_offset, p_vaddr, p_filesz, p_memsz))
        self.sections = []
        shstr_off = e_shoff + e_shstrndx * e_shentsize
        shstr_off_val = struct.unpack_from('<Q', self.b, shstr_off + 0x18)[0]
        shstr_size = struct.unpack_from('<Q', self.b, shstr_off + 0x20)[0]
        shstr = self.b[shstr_off_val:shstr_off_val + shstr_size]
        for i in range(e_shnum):
            off = e_shoff + i * e_shentsize
            sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size = struct.unpack_from('<IIQQQQ', self.b, off)
            name = shstr[sh_name:].split(b'\0', 1)[0].decode('utf-8', 'replace')
            self.sections.append((name, sh_addr, sh_offset, sh_size))
    def sa(self, vaddr, n):
        for (name, addr, off, size) in self.sections:
            if addr <= vaddr < addr + size and size:
                fo = off + (vaddr - addr)
                return self.b[fo:fo+n]
        for (t, off, va, fs, ms) in self.segments:
            if t == 1 and va <= vaddr < va + fs:
                fo = off + (vaddr - va)
                return self.b[fo:fo+n]
        raise KeyError(hex(vaddr))
    def u32(self, a, n=1):
        return struct.unpack_from('<' + 'I'*n, self.sa(a, 4*n))
    def u64(self, a, n=1):
        return struct.unpack_from('<' + 'Q'*n, self.sa(a, 8*n))
    def cstr(self, a):
        out = bytearray()
        while True:
            c = self.sa(a + len(out), 1)
            if not c or c == b'\0':
                break
            out += c
        return out.decode('utf-8', 'replace')

def main():
    path = sys.argv[1]
    e = ELF(path)
    sm = int(sys.argv[2], 16)
    s = [e.u64(sm + 8*i)[0] for i in range(6)]
    print(f"staticMetaObject @ {sm:#x}")
    names = ["superdata", "stringdata", "data", "static_metacall", "relatedMetaObjects", "extradata"]
    for i, n in enumerate(names):
        print(f"  {n:22s} = {s[i]:#x}")
    sd = s[1]
    sd_vals = e.u32(sd, 64)
    print("\n-- stringdata first 80 u32 --")
    print(" ".join(str(v) for v in sd_vals[:80]))
    rev = sd_vals[0]
    print("revision", rev, "classname idx", sd_vals[1], "=", e.cstr(sd + 8*0 + 0) if False else "")
    # decode string block as NUL-terminated utf8 from sd+4? Easier: dump bytes
    raw = e.sa(sd, 4*80)
    # strings are stored after u32 header table; print strings found by reading uint array text at the tail
    # Instead: dump raw cstrings from around sd region up to 2KB
    print("\n-- raw bytes at stringdata (hex) --")
    print(raw[:160].hex())
    # Also dump the qword data table
    data = s[2]
    print(f"\ndata @ {data:#x}")
    try:
        br = b''
        p = data
        # print 128 u32 values
        vals = e.u32(data, 128)
        print(" ".join(str(v) for v in vals))
    except Exception as ex:
        print("data read err", ex)
    # vtable pointers around staticMetaObject
    print("\n-- vtable @ 0x45b058 --")
    try:
        for i in range(12):
            q = e.u64(0x45b058 + 8*i)
            print(f"  +{8*i:#04x}: {q:#x}")
    except Exception as ex:
        print(ex)

if __name__ == '__main__':
    main()
