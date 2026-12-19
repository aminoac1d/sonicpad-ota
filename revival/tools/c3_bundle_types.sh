#!/bin/bash
set -u
B=/root/c2/c3-runtime-bundle.tar.gz
echo "== symlinks in bundle =="
tar -tvzf "$B" 2>/dev/null | awk '$1 ~ /^l/ {print}' | head -20
echo "== member types count =="
tar -tvzf "$B" 2>/dev/null | awk '{c[substr($1,1,1)]++} END{for(k in c) print k,c[k]}'