#!/bin/bash
# E3b2: vendor CPython 3.7 with the vendor venv's site-packages.
set -uo pipefail
APP=/sp/usr/share/klipper-brain/CrealityPrint
SP=/sp/usr/share/creality-env/lib/python3.7/site-packages
export LD_LIBRARY_PATH=/sp/usr/lib
cd "$APP" || exit 1
echo "python: $(/sp/usr/bin/python3.7 -V 2>&1)"
echo "--- import CrealityPrint.settings with venv site-packages ---"
PYTHONPATH="$APP:$SP" /sp/usr/bin/python3.7 - <<'PY' 2>&1 | tail -20
import sys
sys.path.insert(0, "/sp/usr/share/klipper-brain/CrealityPrint")
sys.path.insert(0, "/sp/usr/share/creality-env/lib/python3.7/site-packages")
print("version:", sys.version.split()[0])
import importlib
m = importlib.import_module("CrealityPrint.settings")
print("IMPORT OK:", m.__file__)
print("DEBUG:", getattr(m, "DEBUG", None))
print("APPS:", len(getattr(m, "INSTALLED_APPS", [])))
PY
echo "rc=$?"
echo "--- django availability in that interpreter ---"
PYTHONPATH="$SP" /sp/usr/bin/python3.7 - <<'PY' 2>&1 | tail -6
import django, sys
print("django", django.get_version(), "on", sys.version.split()[0])
PY
echo "rc=$?"
