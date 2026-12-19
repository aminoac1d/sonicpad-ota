#!/bin/bash
M=/root/c2/src/moonraker-0.11.0
grep -RIn "Access-Control-Allow-Headers\|access-control-allow-headers\|cors_domains\|allowed_headers\|cors" "$M/moonraker/components/application.py" "$M/moonraker" | head -80