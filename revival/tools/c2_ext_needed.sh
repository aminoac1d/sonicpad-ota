#!/bin/bash
W="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site"
for f in $(find "$W/klipper/greenlet" "$W/klipper/cffi" "$W/klipper/msgspec" "$W/moonraker/PIL" "$W/moonraker/dbus_fast" "$W/moonraker/streaming_form_data" -name '*.so' 2>/dev/null); do
  echo "== $(echo $f | sed "s|$W/||") =="
  readelf -d "$f" 2>/dev/null | grep NEEDED | sed 's/^ *//'
done | head -120
echo "== device libstdc++ =="; ls -l /root/sp_rootfs/usr/lib/libstdc++.so.6* /root/sp_rootfs/usr/lib/libatomic.so* 2>/dev/null