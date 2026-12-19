#!/bin/bash
for t in ghidra analyzeHeadless rizin rz-bin radare2 r2 objdump aarch64-linux-gnu-objdump llvm-objdump readelf nm file node npm python3; do
  printf "%-28s %s\n" "$t" "$(command -v $t || echo -)"
done
echo "--- apt candidates ---"
apt-cache policy ghidra radare2 rizin binutils-aarch64-linux-gnu 2>/dev/null | grep -E "^[a-z]|Candidate" | head -12