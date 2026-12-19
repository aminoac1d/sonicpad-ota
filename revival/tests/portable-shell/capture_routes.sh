#!/bin/bash
# Drive the running QtWebEngine page through representative routes and save
# screenshots + DOM text (offline integration evidence).
cd /tests || exit 1
routes=(Home PreHeat File networkSetting configWifi wiredNetwork deviceInfo Control Configure)
for r in "${routes[@]}"; do
  echo "===== /$r ====="
  python3 /tests/cdp_nav_shot.py 9222 "#/$r" "/out/ui-$r.png" 4
  python3 /tests/cdp_eval.py 9222 "JSON.stringify({route:'$r', text:document.body.innerText.slice(0,700)})"
done
# PreHeat action: click PLA preheating and wait for the generated gcode.
python3 /tests/cdp_nav_shot.py 9222 "#/PreHeat" /out/ui-PreHeat-before.png 3 >/dev/null
python3 /tests/cdp_click.py 9222 @/tests/expr_rect_preheat.js
sleep 2
python3 /tests/cdp_nav_shot.py 9222 "" /out/ui-PreHeat-after.png 1
echo "===== mock WS tail ====="
grep '^WS printer.gcode.script' /out/ui-mock.log | tail -4
