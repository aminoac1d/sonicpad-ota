#!/usr/bin/env python3
"""Annotate aarch64 objdump text for qt-browser with resolved PLT imports and
rodata string literals. Used for the MyClass native-interface audit."""
import re, sys, os

ART = r"H:\Ai projects\SonicPad\artifacts\phase0b"

def load_plt():
    relocs = []
    in_plt = False
    for line in open(os.path.join(ART, "qt-browser.relocs.txt"), encoding="utf-8", errors="replace"):
        if line.startswith("Relocation section '.rela.plt'"):
            in_plt = True
            continue
        if in_plt and line.startswith("Relocation section"):
            break
        if in_plt:
            m = re.match(r"^([0-9a-f]+)\s+[0-9a-f]+\s+\S+\s+[0-9a-f]+\s+(.+?)\s*\+\s*0$", line.strip())
            if m:
                relocs.append(m.group(2))
    return {0x408cc0 + 16*i: name for i, name in enumerate(relocs)}

def demangle(name):
    # only the imports we care about; strip _Z mangling prefix heuristically
    try:
        import subprocess
        return subprocess.check_output(["c++filt", name], text=True).strip()
    except Exception:
        return name

def read_cstr(f, addr):
    # build section map for data
    pass

def main():
    elf_path = r"H:\Ai projects\SonicPad\artifacts\device\files\qt-browser"
    b = open(elf_path, "rb").read()
    # map vaddr->file offset using known sections from readelf output (parse readelf -SW is overkill; hardcode from earlier)
    # We'll parse the ELF section headers minimally.
    import struct
    e_shoff = struct.unpack_from("<Q", b, 0x28)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", b, 0x3a)
    secs = []
    shstr_off = struct.unpack_from("<Q", b, e_shoff + e_shstrndx*e_shentsize + 0x18)[0]
    shstr = b[shstr_off:shstr_off + 4096]
    for i in range(e_shnum):
        off = e_shoff + i*e_shentsize
        sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size = struct.unpack_from("<IIQQQQ", b, off)
        nm = shstr[sh_name:].split(b"\0",1)[0].decode()
        secs.append((nm, sh_addr, sh_offset, sh_size))
    def v2f(addr):
        for nm, a, o, s in secs:
            if a <= addr < a+s and s:
                return o + (addr - a)
        return None
    def cstr(addr):
        fo = v2f(addr)
        if fo is None: return None
        end = b.find(b"\0", fo)
        return b[fo:end].decode("utf-8", "replace") if end > fo else ""
    plt = load_plt()
    files = sorted(f for f in os.listdir(ART) if (f.startswith("myclass_") or f.startswith("onJsonMsg_full")) and f.endswith(".txt"))
    out = []
    for fn in files:
        out.append("="*100)
        out.append(fn)
        out.append("="*100)
        regs = {}
        for line in open(os.path.join(ART, fn), encoding="utf-8", errors="replace"):
            s = line.rstrip()
            m = re.search(r"^\s*([0-9a-f]+):\s+(.*)$", s)
            if not m:
                continue
            addr = int(m.group(1), 16); ins = m.group(2)
            ann = ""
            # adrp
            ma = re.match(r"adrp\s+(x\d+),\s*([0-9a-f]+)", ins)
            if ma:
                regs[ma.group(1)] = int(ma.group(2), 16)
            # add xN, xM, #imm
            md = re.match(r"add\s+(x\d+),\s*(x\d+),\s*#0x([0-9a-f]+)", ins)
            if md and md.group(2) in regs:
                val = regs[md.group(2)] + int(md.group(3), 16)
                regs[md.group(1)] = val
                cs = cstr(val)
                if cs and len(cs) >= 2:
                    ann = f"  ; '{cs[:120]}'"
            # ldr xN, [xM, #imm]
            ml = re.match(r"ldr\s+(x\d+),\s*\[(x\d+),\s*#(0x[0-9a-f]+)\]", ins)
            if ml and ml.group(2) in regs:
                val = regs[ml.group(2)] + int(ml.group(3), 16)
                regs[ml.group(1)] = val
                # if it's a 64-bit pointer in data, read qword
                fo = v2f(val)
                cs = None
                if fo is not None and fo+8 <= len(b):
                    q = struct.unpack_from("<Q", b, fo)[0]
                    cs = cstr(q)
                if cs and len(cs) >= 2:
                    ann = f"  ; -> '{cs[:120]}'"
                else:
                    cs = cstr(val)
                    if cs and len(cs) >= 2:
                        ann = f"  ; '{cs[:120]}'"
            # bl
            mb = re.search(r"\bbl\s+([0-9a-f]+)", ins)
            if mb:
                tgt = int(mb.group(1), 16)
                if tgt in plt:
                    ann = "  ; IMP " + demangle(plt[tgt])
                elif tgt >= 0x408ca0:
                    ann = "  ; call internal " + hex(tgt)
            out.append(s + ann)
    open(os.path.join(ART, "myclass_annotated.txt"), "w", encoding="utf-8").write("\n".join(out))
    print("wrote", len(out), "lines")

if __name__ == "__main__":
    main()
