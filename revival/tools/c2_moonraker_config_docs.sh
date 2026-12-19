#!/bin/bash
M=/root/c2/src/moonraker-0.11.0
echo "== moonraker sample config / trusted_clients =="; grep -RIn "trusted_clients\|\[server\]\|klippy_uds_address" "$M/docs" "$M/moonraker" | head -80
echo "== example config files =="; find "$M" -maxdepth 3 -iname "*.conf" -o -iname "*example*" | head -20