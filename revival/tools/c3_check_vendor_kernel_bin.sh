#!/bin/bash
set +e
F="/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/vendor-kernel-4.9.191.bin"
file "$F"; ls -lh "$F"; xxd -l 64 "$F"
# try common compression extraction if gzip/zstd/xz is present
for tool in gzip zstd xz; do :; done
strings -a "$F" | grep -m1 "Linux version" || true