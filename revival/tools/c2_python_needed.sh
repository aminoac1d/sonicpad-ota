#!/bin/bash
echo "== python binary needed =="; readelf -d /root/c2/python/bin/python3.12 | grep NEEDED
echo "== lib-dynload needed summary =="
find /root/c2/python/lib/python3.12/lib-dynload -name '*.so' | head -5
for f in $(find /root/c2/python/lib/python3.12/lib-dynload -name '*.so' | head -30); do readelf -d "$f" 2>/dev/null | grep NEEDED | tr '\n' ' '; echo "  <- $(basename $f)"; done | sort | uniq -c | sort -nr | head -20
echo "== device lib size =="; du -sh /root/sp_rootfs/lib /root/sp_rootfs/usr/lib 2>/dev/null
ls -l /root/sp_rootfs/lib/ld-linux-aarch64.so.1 /root/sp_rootfs/lib/libc.so.6 /root/sp_rootfs/lib/libm.so.6 /root/sp_rootfs/lib/libpthread.so.0 /root/sp_rootfs/lib/libdl.so.2 /root/sp_rootfs/lib/librt.so.1 /root/sp_rootfs/lib/libgcc_s.so.1 2>/dev/null