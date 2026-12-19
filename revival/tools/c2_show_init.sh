#!/bin/bash
echo "== init lines 18-90 =="; nl -ba /root/c2/initramfs49-full/init | sed -n '18,90p'