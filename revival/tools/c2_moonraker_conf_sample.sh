#!/bin/bash
M=/root/c2/src/moonraker-0.11.0
echo "== docs/moonraker.conf =="; cat "$M/docs/moonraker.conf"
echo "== configuration server/authorization lines =="; sed -n '61,105p' "$M/docs/configuration.md"; sed -n '450,525p' "$M/docs/configuration.md"