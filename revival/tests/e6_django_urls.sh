#!/bin/bash
# E6: static/runtime enumeration of the vendor Django URL map and settings.
set -uo pipefail
APP=/sp/usr/share/klipper-brain/CrealityPrint
SP=/sp/usr/share/creality-env/lib/python3.7/site-packages
export LD_LIBRARY_PATH=/sp/usr/lib
export PYTHONPATH="$APP:$SP"
export HOME=/tmp
export DJANGO_SETTINGS_MODULE=CrealityPrint.settings
cd "$APP" || exit 1

/sp/usr/bin/python3.7 - <<'PY' 2>&1 | tail -220
import django, sys
print("python", sys.version.split()[0], "django", django.get_version())
try:
    django.setup()
except Exception as e:
    import traceback; traceback.print_exc()
    raise SystemExit(1)

from django.conf import settings
for k in ("ROOT_URLCONF", "DEBUG", "ALLOWED_HOSTS", "INSTALLED_APPS", "MIDDLEWARE",
          "DATABASES", "TIME_ZONE", "USE_TZ", "STATIC_URL", "STATIC_ROOT",
          "MEDIA_URL", "MEDIA_ROOT", "WSGI_APPLICATION", "CORS_ORIGIN_ALLOW_ALL"):
    try:
        print("SETTING", k, "=", repr(getattr(settings, k)))
    except Exception as e:
        print("SETTING", k, "ERR", e)

from django.urls import get_resolver
def walk(patterns, prefix=""):
    for p in patterns:
        pat = str(getattr(p, "pattern", p))
        full = prefix + pat
        if hasattr(p, "url_patterns"):
            yield from walk(p.url_patterns, full)
        else:
            cb = getattr(p, "callback", None)
            name = getattr(p, "name", None)
            yield full, name, cb
try:
    for full, name, cb in walk(get_resolver().url_patterns):
        print("URL", repr(full), "name=", name)
except Exception as e:
    import traceback; traceback.print_exc()
PY
