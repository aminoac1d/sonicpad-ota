#!/bin/bash
K=/root/c2/src/klipper-0.14.0
M=/root/c2/src/moonraker-0.11.0
echo "== klipper install scripts =="; ls "$K/scripts" | grep -iE "install|requirements|wheel"; grep -RIn --include='*.sh' -E "pip install|python_wheels|--find-links|klippy-requirements" "$K/scripts" 2>/dev/null | head -50
echo "== moonraker wheelhouse =="; find "$M" -maxdepth 4 -type d -name "*wheel*" -print; find "$M" -maxdepth 4 -type f -name "*.whl" | head -30
echo "== moonraker scripts =="; ls "$M/scripts" | head -50; grep -RIn --include='*.sh' -E "pip install|python_wheels|--find-links|requirements" "$M/scripts" 2>/dev/null | head -80
echo "== libnacl usage =="; grep -RIn "libnacl\|sodium" "$M/moonraker" | head -30
echo "== pillow usage =="; grep -RIn "PIL\|pillow" "$M/moonraker" | head -20