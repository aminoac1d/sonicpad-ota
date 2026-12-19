#!/bin/bash
B=/root/sp_rootfs/bin/busybox
file "$B" 2>/dev/null; readelf -d "$B" 2>/dev/null | grep NEEDED || true
ls -lh "$B"