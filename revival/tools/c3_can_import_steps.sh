#!/bin/bash
set +e
SITE="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/klipper"
CAN="/mnt/h/Ai projects/SonicPad/artifacts/phase0c3/proto/site/python-can"
PYTHONPATH="$SITE:$CAN" timeout 30 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B -c "import aenum; print('aenum ok', aenum.__version__)" 2>&1; echo "aenum rc=$?"
PYTHONPATH="$SITE:$CAN" timeout 30 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B -c "import wrapt; print('wrapt ok', wrapt.__version__)" 2>&1; echo "wrapt rc=$?"
PYTHONPATH="$SITE:$CAN" timeout 30 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 -B -c "import can; print('can ok', can.__version__)" 2>&1; echo "can rc=$?"