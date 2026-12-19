#!/bin/bash
set -e
L=/root/c2/runtime/lib
mkdir -p "$L"
ln -sf /root/sp_rootfs/usr/lib/libsodium.so.18 "$L/libsodium.so.23"
echo "== libnacl with device libsodium 1.0.11 (alias .so.23) under qemu =="
PYTHONDONTWRITEBYTECODE=1 LD_LIBRARY_PATH="$L:/root/sp_rootfs/usr/lib" qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 - <<'PY'
import sys
sys.path.insert(0, "/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/moonraker")
from libnacl.sign import Signer, Verifier
import libnacl
print("libsodium loaded", libnacl.nacl)
s=Signer(); v=Verifier(s.verify_key); sig=s.sign(b"test")
print("signature verify", v.verify(sig))
print("verify key", s.verify_key.hex()[:16])
PY
echo "rc=$?"