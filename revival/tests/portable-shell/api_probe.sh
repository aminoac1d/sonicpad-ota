#!/bin/bash
# Representative Django (vendor Cython app) API responses in the isolated
# Debian arm64 test container. Read-only GETs; no hardware is touched.
set -u
BASE=http://127.0.0.1:8004
probe() {
  local name="$1"; shift
  local url="$1"
  local out="/tmp/probe_body"
  local code
  code=$(curl -s --max-time 30 -o "$out" -w '%{http_code}' "$BASE$url")
  echo "### $name"
  echo "URL $BASE$url"
  echo "HTTP $code"
  head -c 700 "$out"; echo; echo
}
probe machine_first_boot '/settings/machine_info/?method=get_first_boot_device_status'
probe machine_info '/settings/machine_info/?method=get_machine_info'
probe machine_brain '/settings/machine_info/?method=get_brain_info'
probe multi_current '/settings/multimachine/?method=get_current_printer'
probe multi_list '/settings/multimachine/?method=get_multi_printer_info'
probe material_default '/settings/material/?method=get_default_material'
probe ip_current '/settings/ip/?method=get_current_ip_address_info'
probe wifi_status '/settings/wifi/?method=get_current_status'
probe cam_url '/settings/cam/?method=get_cam_url'
probe screen_brightness '/settings/screen_params/?method=get_screen_brightness'
probe sysupgrade_info '/settings/system_upgrade/?method=get_system_upgrade_info'
probe timelapse_config '/time_lapse/time_lapse/?method=get_config_params'
probe files_list '/files/?method=get_files_list&location_type=desk&page=1&page_size=10&order_by=-date'
probe voice_switch '/control/command?method=get_voice_prompt_switch'
probe emergency_config '/control/command?method=get_emergency_stop_config'
probe laser_model '/control/command?method=get_laser_print_model'
