#!/bin/bash
M=/root/c2/src/moonraker-0.11.0
grep -n "provider_type\|PROVIDER\|systemd_dbus\|supervisor" "$M/moonraker/components/machine.py" | head -80