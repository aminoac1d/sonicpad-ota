#!/usr/bin/env python
"""Django entrypoint with universal BootGuide config-compat middleware.

Original vendor management commands are unchanged.  The middleware is added
to Django's MIDDLEWARE list before runserver builds its request handler; it
only wraps the original /files/ copy_file response for printer.cfg targets.
"""
import os
import sys

sys.path.insert(0, "/usr/lib/sonicpad")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "CrealityPrint.settings")

try:
    import django
    django.setup()
    from django.conf import settings
    _mw_name = "phase3j_bootguide_compat.SonicPadBootGuideConfigMiddleware"
    _mw = list(getattr(settings, "MIDDLEWARE", []))
    if _mw_name not in _mw:
        settings.MIDDLEWARE = _mw + [_mw_name]
except Exception:
    # Preserve the original Django command behavior even if the optional
    # compatibility hook cannot initialize; the concurrency/config validator
    # remains available through the BootGuide copy hook paths.
    pass

try:
    from django.core.management import execute_from_command_line
except ImportError as exc:
    raise ImportError(
        "Couldn't import Django. Are you sure it's installed and "
        "available on your PYTHONPATH environment variable? Did you "
        "forget to activate a virtual environment?"
    ) from exc

execute_from_command_line(sys.argv)
