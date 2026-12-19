#!/bin/bash
echo "== docker from WSL: mount WSL path test =="
docker run --rm --platform linux/arm64 -v /root/c2:/work quay.io/pypa/manylinux2014_aarch64:latest bash -lc 'ls /work 2>&1 | head -5' 2>&1 | tail -8
echo "rc=${PIPESTATUS[0]}"
echo "== docker from WSL: mount Windows path test =="
docker run --rm --platform linux/arm64 -v "H:/Ai projects/SonicPad/artifacts/phase0c2:/work" quay.io/pypa/manylinux2014_aarch64:latest bash -lc 'ls /work 2>&1 | head -5' 2>&1 | tail -8
echo "rc=${PIPESTATUS[0]}"