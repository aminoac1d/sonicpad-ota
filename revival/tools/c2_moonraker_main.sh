#!/bin/bash
M=/root/c2/src/moonraker-0.11.0
grep -n "add_argument\|add_option\|data_path\|config_file\|def main" "$M/moonraker/server.py" | tail -80
sed -n '45,150p' "$M/moonraker/server.py"