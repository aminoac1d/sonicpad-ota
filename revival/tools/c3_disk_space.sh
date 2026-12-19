#!/bin/bash
set +e
df -h /root | tail -1
du -sh --apparent-size /root/sp_rootfs 2>/dev/null
which mksquashfs unsquashfs mksquashfs 2>/dev/null
ls -lh "/mnt/h/Ai projects/SonicPad/artifacts/firmware/extract-1.0.6.54.20/swu/rootfs"