#!/bin/sh
set -e
mkdir -p /tmp/moonraker-data /tmp/moonraker-logs /opt/runtime/gcodes
cd /opt/runtime/klipper
PYTHONPATH=/opt/runtime/site/guard:/opt/runtime/site/klipper:/opt/runtime/site/python-can /opt/runtime/python/bin/python3.12 klippy/klippy.py /opt/runtime/config/printer-sim-full.cfg -o /tmp/klipper.out -d /opt/runtime/dict/klipper.dict -a /tmp/klippy_uds -I /tmp/klippy_input -l /tmp/klipper.log &
i=0
while [ ! -S /tmp/klippy_uds ] && [ $i -lt 60 ]; do sleep 1; i=$((i+1)); done
PYTHONPATH=/opt/runtime/site/guard:/opt/runtime/site/moonraker:/opt/runtime/moonraker-0.11.0 /opt/runtime/python/bin/python3.12 /opt/runtime/moonraker-0.11.0/moonraker/moonraker.py -d /tmp/moonraker-data -c /opt/runtime/config/moonraker.cfg -l /tmp/moonraker.log &
wait