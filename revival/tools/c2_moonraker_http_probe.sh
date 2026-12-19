#!/bin/bash
set +e
for path in "/server/info" "/printer/info" "/printer/objects/list" "/server/history/list?limit=5" "/server/config"; do
  echo "===== GET $path ====="
  curl -sS --max-time 5 "http://127.0.0.1:7125$path" | head -c 2000; echo
done
echo "===== POST gcode G4 P100 ====="
curl -sS --max-time 5 -X POST "http://127.0.0.1:7125/printer/gcode/script?script=G4%20P100" -D - | head -20
echo
echo "===== POST gcode M114 ====="
curl -sS --max-time 5 -X POST "http://127.0.0.1:7125/printer/gcode/script?script=M114" -D - | head -20
echo
echo "===== oneshot token ====="
curl -sS --max-time 5 "http://127.0.0.1:7125/access/oneshot_token" | head -c 500; echo