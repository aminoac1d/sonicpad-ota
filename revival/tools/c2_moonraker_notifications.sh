#!/bin/bash
M=/root/c2/src/moonraker-0.11.0
grep -RIn "notify_proc_stat_update\|proc_stat_update\|notify_status_update\|notify_klippy_ready" "$M/moonraker" | head -60