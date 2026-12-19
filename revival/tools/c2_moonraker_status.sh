#!/bin/bash
sleep 20
echo "== process =="; ps -p $(cat /root/c2/moonraker.pid) -o pid,etime,stat,cmd 2>&1 | head -3
echo "== server info =="; curl -s --max-time 3 http://127.0.0.1:7125/server/info | head -c 1200; echo
echo "== log tail =="; tail -50 /root/c2/moonraker-live.log