#!/bin/bash
set -e
K=/root/c2/src/klipper-0.14.0
M=/root/c2/src/moonraker-0.11.0
W="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto"
cp "$W/klipper/klippy/chelper/c_helper.so" "$K/klippy/chelper/c_helper.so"
touch "$K/klippy/chelper/c_helper.so"
echo "== Klipper imports + c_helper under qemu + device glibc 2.23 =="
PYTHONDONTWRITEBYTECODE=1 qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 - <<'PY'
import sys, os
sys.path.insert(0, "/root/c2/src/klipper-0.14.0/klippy")
sys.path.insert(0, "/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/klipper")
import cffi, greenlet, jinja2, markupsafe, serial, msgspec
print("cffi", cffi.__version__, "greenlet", greenlet.__version__, "jinja2", jinja2.__version__, "markupsafe", markupsafe.__version__, "serial", serial.__version__)
import chelper
ffi, lib = chelper.get_ffi()
print("klipper c_helper loaded", lib)
# call a pure helper to make sure the library runs
print("klipper c_helper serialqueue stats size", ffi.sizeof("struct serialqueue"))
PY
echo "== Moonraker import checks =="
PYTHONDONTWRITEBYTECODE=1 LD_LIBRARY_PATH=/root/sp_rootfs/usr/lib qemu-aarch64 -L /root/sp_rootfs /root/c2/python/bin/python3.12 - <<'PY'
import sys
sys.path.insert(0, "/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/moonraker")
sys.path.insert(0, "/root/c2/src/moonraker-0.11.0")
import tornado, jinja2, markupsafe, PIL, libnacl, dbus_fast, streaming_form_data, zeroconf, apprise
print("tornado", tornado.version, "jinja2", jinja2.__version__, "markupsafe", markupsafe.__version__, "PIL", PIL.__version__, "zeroconf", zeroconf.__version__, "apprise", apprise.__version__)
from libnacl.sign import Signer, Verifier
s=Signer(); v=Verifier(s.verify_key); v.verify(s.sign(b"test")); print("libnacl sign/verify ok")
import moonraker
print("moonraker import ok")
PY