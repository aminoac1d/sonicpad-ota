#!/bin/bash
M=/root/c2/src/moonraker-0.11.0
grep -RIn "server/database\|database/item\|namespace" "$M/moonraker/components/database.py" "$M/moonraker/components/application.py" | head -40