#!/bin/bash
set -e
cp /root/c2/src/klipper-0.14.0/out/klipper.dict "/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/klipper/out/klipper.dict"
cp /root/c2/runtime/config/printer-sim-full.cfg /tmp/printer-sim-full.cfg
sed 's#path: /root/c2/runtime/gcodes#path: /opt/runtime/gcodes#' /tmp/printer-sim-full.cfg > "/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/runtime-config/printer-sim-full.cfg"