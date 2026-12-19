#!/bin/bash
echo "== klipper log key lines =="; grep -nE "error|Error|ERROR|Traceback|Exception|config|Config|shutdown|Unable|Unknown|Missing|Option|Error" /root/c2/klipper-batch.log | head -80
echo "== log head =="; head -40 /root/c2/klipper-batch.log
echo "== stdout lines? =="; wc -l /root/c2/klipper-batch.log