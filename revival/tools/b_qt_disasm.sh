#!/bin/bash
B="/mnt/h/Ai projects/SonicPad/artifacts/device/files/qt-browser"
O="/mnt/h/Ai projects/SonicPad/artifacts/phase0b"
aarch64-linux-gnu-objdump -d --demangle --no-show-raw-insn "$B" > "$O/qt-browser.disasm.txt"
echo "disasm lines: $(wc -l < "$O/qt-browser.disasm.txt")"
echo "=== MyClass symbols in disasm ==="
grep -nE "^[0-9a-f]+ <(MyClass|QQmlPrivate::createInto<MyClass>|ReplyTimeout)" "$O/qt-browser.disasm.txt" | head -20
echo "=== vtable dump ==="
python3 - <<'PY'
import sys, struct
sys.path.insert(0, "/mnt/h/Ai projects/SonicPad/tools")
from elf_meta import ELF
e = ELF("/mnt/h/Ai projects/SonicPad/artifacts/device/files/qt-browser")
for name, a in [("vtable MyClass", 0x45b058), ("vtable ReplyTimeout", 0x45b110), ("staticMetaObject MyClass", 0x45b028), ("staticMetaObject ReplyTimeout", 0x45b0e0)]:
    print(name, hex(a))
    for i in range(14):
        q = e.u64(a + 8*i)[0]
        print(f"  +{i}: {q:#x}")
PY