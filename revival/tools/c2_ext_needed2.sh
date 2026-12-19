#!/bin/bash
W="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site"
find "$W/klipper/greenlet" "$W/klipper/cffi" "$W/klipper/msgspec" "$W/moonraker/PIL" "$W/moonraker/dbus_fast" "$W/moonraker/streaming_form_data" -name '*.so' -print0 2>/dev/null | while IFS= read -r -d '' f; do
  deps=$(readelf -d "$f" 2>/dev/null | grep NEEDED | sed -E 's/.*\[(.*)\]/\1/' | tr '\n' ' ')
  printf '%s :: %s\n' "$(basename "$f")" "$deps"
done | sort -t: -k3 | uniq -f2 -c | head -40
echo "== unique needed libs =="
find "$W/klipper/greenlet" "$W/klipper/cffi" "$W/klipper/msgspec" "$W/moonraker/PIL" "$W/moonraker/dbus_fast" "$W/moonraker/streaming_form_data" -name '*.so' -print0 2>/dev/null | while IFS= read -r -d '' f; do readelf -d "$f" 2>/dev/null | grep NEEDED | sed -E 's/.*\[(.*)\]/\1/'; done | sort -u
echo "== libstdc++ location =="; find /root/sp_rootfs -name 'libstdc++.so.6*' -o -name 'libatomic.so*' 2>/dev/null | head -10