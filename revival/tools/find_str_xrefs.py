#!/usr/bin/env python3
"""Find code references (adrp/add) to specific rodata strings in qt-browser."""
import re, sys, struct, os
sys.path.insert(0, os.path.dirname(__file__))
from elf_meta import ELF

ELF_PATH = r"H:\Ai projects\SonicPad\artifacts\device\files\qt-browser"
DIS = r"H:\Ai projects\SonicPad\artifacts\phase0b\qt-browser.disasm.txt"
TARGETS = [
    "/mnt/UDISK/QtStorage.json", "/mnt/UDISK/QtConfig.config", "ai_engine",
    "/mnt/UDISK/statistic.log", "/mnt/UDISK/TestReport.json", "/tmp/web_load_done",
    "/tmp/browser_reload", "/mnt/UDISK/printer_logs/qt.log",
    "/mnt/UDISK/info.txt", "/mnt/UDISK/ai_pic0.jpg", "/usr/share/web/pad/config.json",
    "/usr/share/fluidd-pad/cxbin.json",
]

def main():
    e = ELF(ELF_PATH)
    b = e.b
    # map string -> address by scanning .rodata/.data sections
    name2addr = {}
    for nm, addr, off, size in e.sections:
        if not size or nm not in (".rodata", ".data", ".data.rel.ro"):
            continue
        chunk = b[off:off+size]
        for t in TARGETS:
            idx = chunk.find(t.encode() + b"\0")
            while idx != -1:
                if idx == 0 or chunk[idx-1] == 0:
                    name2addr.setdefault(t, []).append(addr + idx)
                idx = chunk.find(t.encode() + b"\0", idx + 1)
    addr2name = {}
    for t, addrs in name2addr.items():
        for a in addrs:
            addr2name.setdefault(a, []).append(t)
    print("target string addresses:")
    for t in TARGETS:
        print(f"  {t}: {[hex(x) for x in name2addr.get(t, [])]}")
    # scan disassembly
    regs = {}
    hits = []
    prev = ""
    for line in open(DIS, encoding="utf-8", errors="replace"):
        m = re.match(r"^\s*([0-9a-f]+):\s+(.*)$", line)
        if not m:
            continue
        a = int(m.group(1), 16); ins = m.group(2).strip()
        ma = re.match(r"adrp\s+(x\d+),\s*([0-9a-f]+)", ins)
        if ma:
            regs[ma.group(1)] = int(ma.group(2), 16)
        md = re.match(r"add\s+(x\d+),\s*(x\d+),\s*#0x([0-9a-f]+)", ins)
        if md and md.group(2) in regs:
            val = regs[md.group(2)] + int(md.group(3), 16)
            regs[md.group(1)] = val
            if val in addr2name:
                hits.append((a, val, addr2name[val], prev))
        # also ldr literal/pointer may refer directly to string addr
        if "0x45" in ins or "0x43" in ins:
            pass
        prev = line.strip()
    print("\nxrefs:")
    for a, val, names, prev in hits:
        print(f"  {a:#x} -> {val:#x} {names}   (prev: {prev[:110]})")

if __name__ == "__main__":
    main()
