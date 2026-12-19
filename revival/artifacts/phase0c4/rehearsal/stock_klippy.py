#!/usr/bin/env python3
"""Offline mock of the stock vendor Klipper process and its Unix socket."""
import argparse
import os
import socket
import time

ap = argparse.ArgumentParser()
ap.add_argument("--uds", default="/tmp/klippy_uds")
args = ap.parse_args()
try:
    os.unlink(args.uds)
except FileNotFoundError:
    pass
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.bind(args.uds)
s.listen(5)
while True:
    time.sleep(3600)
