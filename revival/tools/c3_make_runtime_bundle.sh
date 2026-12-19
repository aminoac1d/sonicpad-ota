#!/bin/bash
# Build a Phase 0C-3 runtime bundle from the tested initramfs runtime tree.
set -e
I=/root/c2/initramfs49-full/opt
OUT=/root/c2/c3-runtime-bundle.tar.gz
tar -C "$I" -czf "$OUT" sonicpad-runtime
sha256sum "$OUT"
ls -lh "$OUT"
