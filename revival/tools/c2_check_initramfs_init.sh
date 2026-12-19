#!/bin/bash
echo "== qemu processes =="; pgrep -af qemu-system-aarch64 || echo none
echo "== init head =="; head -20 /root/c2/initramfs49-full/init