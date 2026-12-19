#!/bin/bash
set +e
K=/root/c2/src/klipper-0.14.0
PY=/root/c2/python/bin/python3.12
SITE="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/klipper"
echo "== Klipper import-test under qemu =="
cd "$K"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$SITE" qemu-aarch64 -L /root/sp_rootfs "$PY" klippy/klippy.py --import-test 2>&1 | tail -20
echo "rc=${PIPESTATUS[0]}"
echo "== Moonraker import (full environment) =="
PYTHONDONTWRITEBYTECODE=1 LD_LIBRARY_PATH="/root/c2/runtime/lib:/root/sp_rootfs/usr/lib" qemu-aarch64 -L /root/sp_rootfs "$PY" - <<'PY'
import sys
sys.path.insert(0, "/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/moonraker")
sys.path.insert(0, "/root/c2/src/moonraker-0.11.0")
import tornado, jinja2, markupsafe, PIL, libnacl, dbus_fast, streaming_form_data, zeroconf, apprise
print("tornado", tornado.version, "jinja2", jinja2.__version__, "markupsafe", markupsafe.__version__, "PIL", PIL.__version__, "zeroconf", zeroconf.__version__, "apprise", apprise.__version__)
from libnacl.sign import Signer, Verifier
import libnacl.encode
s=Signer(); sig=s.sign(b"test"); v=Verifier(libnacl.encode.hex_encode(s.vk)); print("libnacl sign/verify ok", v.verify(sig))
import moonraker
print("moonraker import ok")
PY
echo "rc=$?"