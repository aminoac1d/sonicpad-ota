#!/bin/bash
M=/root/c2/src/moonraker-0.11.0
sed -n '80,190p' "$M/moonraker/components/proc_stats.py"
echo "== event/notification mapping =="; grep -n "register_notification\|send_event\|notify_" "$M/moonraker/server.py" | head -60
echo "== common notification =="; sed -n '460,500p' "$M/moonraker/common.py"