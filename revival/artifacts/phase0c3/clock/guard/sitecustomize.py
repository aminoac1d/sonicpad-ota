"""Narrow compatibility guard for 4.9.191's invalid clock_getres results.

Only runs inside the private runtime.  It changes nothing unless
time.get_clock_info('monotonic'/'perf_counter').resolution is clearly invalid.
"""
import math
import time

try:
    _orig_get_clock_info = time.get_clock_info

    def _guarded_get_clock_info(name):
        info = _orig_get_clock_info(name)
        if name in ("monotonic", "perf_counter"):
            try:
                res = info.resolution
                if (not isinstance(res, (int, float)) or
                        not math.isfinite(res) or res <= 0.0 or res > 1e-3):
                    try:
                        info.resolution = 1e-9
                        return info
                    except Exception:
                        return type(info)(
                            implementation=info.implementation,
                            monotonic=info.monotonic,
                            adjustable=info.adjustable,
                            resolution=1e-9,
                        )
            except Exception:
                pass
        return info

    time.get_clock_info = _guarded_get_clock_info
except Exception:
    # Never make normal Python startup fail because of the guard.
    pass
