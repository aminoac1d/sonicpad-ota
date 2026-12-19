#!/bin/bash
sleep 8
echo "== process =="; ps -p $(cat /root/c2/klippy.pid) -o pid,etime,stat,cmd 2>&1 | head -3
echo "== log =="; cat /root/c2/klipper-live.log
echo "== stdout =="; cat /root/c2/klipper-live.stdout
echo "== socket =="; ls -l /tmp/klippy_uds /tmp/klippy_input 2>&1