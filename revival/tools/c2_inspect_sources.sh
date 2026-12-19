#!/bin/bash
cd /root/c2/src/klipper-0.14.0
echo "== klipper top =="; ls
echo "== klippy chelper =="; ls klippy/chelper | head -40
echo "== chelper Makefile / init =="; sed -n '1,160p' klippy/chelper/Makefile 2>/dev/null; echo "--- init.py ---"; sed -n '1,160p' klippy/chelper/__init__.py 2>/dev/null
echo "== simulator/fake/test refs =="; grep -RIn --exclude-dir=.git -E "simulat|fake_mcu|dummy.*mcu|mock.*mcu|Mcu.*sim|virtual.*mcu" klippy scripts test 2>/dev/null | head -60
echo "== klippy tests =="; find . -maxdepth 3 -type d -name "*test*" | head -20
echo "== moonraker top =="; ls /root/c2/src/moonraker-0.11.0
echo "== moonraker version strings =="; grep -RIn --include='*.py' -E "version|__version__" /root/c2/src/moonraker-0.11.0/moonraker | head -20
echo "== moonraker scripts =="; ls /root/c2/src/moonraker-0.11.0/scripts | head -30