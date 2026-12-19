#!/bin/bash
set -u
qemu-aarch64 -L /root/sp_rootfs /root/sp_rootfs/bin/busybox --list 2>/dev/null | grep -E '^(awk|sed|sha256sum|stat|du|df|ps|nc|wget|curl|find|readlink|mkdir|rm|kill|sleep|date|tr|grep)$' | sort -u