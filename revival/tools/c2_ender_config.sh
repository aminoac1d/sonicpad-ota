#!/bin/bash
K=/root/c2/src/klipper-0.14.0
echo "== ender3 s1 config head =="; sed -n '1,60p' "$K/config/printer-creality-ender3-s1-2021.cfg"
echo "== mcu serial definitions =="; grep -RIn "^\[mcu\]\|^serial:" "$K/config/printer-creality-ender3-s1-2021.cfg" "$K/config/generic-creality-v4.2.7.cfg" | head
echo "== macors test cfg head =="; head -30 "$K/test/klippy/macros.cfg"
echo "== commands test =="; head -20 "$K/test/klippy/commands.test"