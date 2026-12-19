#!/bin/bash
K=/root/c2/src/klipper-0.14.0
ls "$K/test/configs"
echo "== pick configs with ADC/linux/simulator =="
grep -RIn "CONFIG_MACH_LINUX\|CONFIG_MACH_SIMU\|ADC_MAX\|CONFIG_WANT_ADC" "$K/test/configs" "$K/src/Kconfig" "$K/src/simulator" "$K/src/linux" 2>/dev/null | head -80