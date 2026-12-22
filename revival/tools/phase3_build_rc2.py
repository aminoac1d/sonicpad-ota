#!/usr/bin/env python3
"""RC2 wrapper for the reproducible Phase 3 release builder.

The implementation lives in phase3_build_rc1.py (historical name); its defaults
were updated for RC2. This wrapper makes the RC2 entry point explicit.
"""
import phase3_build_rc1 as builder


if __name__ == "__main__":
    raise SystemExit(builder.main())
