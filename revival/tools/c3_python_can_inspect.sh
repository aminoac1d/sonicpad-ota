#!/bin/bash
set -e
# Show non-stdlib imports and version requirements in python-can 3.3.4
cd /root/c2/src
rm -rf /root/c2/src/python-can-3.3.4
tar xzf "/mnt/h/Ai projects/SonicPad/sources/upstream/c3/python-can-3.3.4.tar.gz" -C /root/c2/src
cd /root/c2/src/python-can-3.3.4
grep -RIn "^import \|^from " can | grep -Ev "from \.|from can|import can|import (os|sys|time|logging|threading|collections|typing|enum|errno|struct|socket|select|ctypes|array|binascii|re|weakref|copy|itertools|abc|contextlib|warnings|traceback|queue|random|math|json|argparse|tempfile|functools|io|pathlib|subprocess|platform)" | head -80
echo "== setup.py dependencies =="; grep -n "install_requires\\|extras_require\\|aenum\\|wrapt\\|typing" setup.py can/*.py | head -40