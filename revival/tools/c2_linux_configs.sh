#!/bin/bash
K=/root/c2/src/klipper-0.14.0
echo "== configs mentioning linux/gpiochip =="; grep -RIn "gpiochip\|CONFIG_MACH_LINUX\|serial: /tmp/klipper_host_mcu" "$K/config" "$K/docs" | head -40
echo "== example-cartesian head =="; sed -n '1,80p' "$K/config/example-cartesian.cfg"
echo "== klipper host mcu docs =="; grep -RIn "klipper_host_mcu\|linux process" "$K/docs" | head -20