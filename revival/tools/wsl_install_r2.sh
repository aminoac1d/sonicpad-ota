#!/bin/bash
set -e
export DEBIAN_FRONTEND=noninteractive
apt-cache policy radare2 radare2-r2ghidra r2ghidra 2>/dev/null | grep -E "^[a-z]|Candidate" | head -10
apt-get update -qq >/tmp/apt-update.log 2>&1 || { tail -5 /tmp/apt-update.log; exit 1; }
apt-get install -y -qq --no-install-recommends radare2 binutils-aarch64-linux-gnu python3-pip >/tmp/apt-install.log 2>&1 || { tail -10 /tmp/apt-install.log; exit 1; }
echo "r2: $(r2 -v | head -1)"
echo "r2 plugins:"; r2 -q -c "L" /bin/true 2>/dev/null | head -5
apt-cache search r2ghidra 2>/dev/null | head -3