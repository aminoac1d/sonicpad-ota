#!/bin/bash
grep -n -A8 -B5 "_clock_resolution" /root/c2/python/lib/python3.12/asyncio/base_events.py | head -80