#!/bin/sh
# Controlled restart of the printing/runtime services after a release switch.
# The Python controller checks all printer instances, serializes operations,
# verifies listeners/UDS/version identity, and returns a nonzero failure if any
# service does not stop or become ready. No error suppression is used here.
set -u
exec /usr/bin/python3.7 /usr/lib/sonicpad/service_control.py --root /mnt/UDISK/sonicpad restart "$@"
