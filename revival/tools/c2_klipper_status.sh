#!/bin/bash
sleep 3
echo "== process =="; ps -p $(cat /root/c2/klippy.pid) -o pid,etime,cmd 2>&1 | head -3
echo "== klipper log key =="; grep -nE "Printer is ready|API server|Traceback|ERROR|error|mcu 'mcu'|Shutdown|Protocol|exiting|Exiting" /root/c2/klipper-live.log | head -30
echo "== log tail =="; tail -25 /root/c2/klipper-live.log