#!/bin/bash
set +e
CAN=/root/c2/can-site
echo "== can-site =="; ls "$CAN" | head; ls "$CAN/can" | head
PYTHONPATH="$CAN" timeout 30 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B -c "import can; print('OK', can.__version__)" > /root/c2/c3-can-import.log 2>&1
echo "plain rc=$?"; cat /root/c2/c3-can-import.log
echo "== submodule import tests =="
for mod in can.listener can.io can.util can.message can.bus can.thread_safe_bus can.notifier can.interfaces can.interface can.broadcastmanager; do
  PYTHONPATH="$CAN" timeout 20 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B -c "import $mod; print('$mod OK')" >/tmp/c3mod.log 2>&1
  rc=$?; echo "$mod rc=$rc: $(tail -3 /tmp/c3mod.log | tr '\n' ' ')"
done