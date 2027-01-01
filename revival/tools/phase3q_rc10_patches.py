#!/usr/bin/env python3
"""RC10 rootfs UI/status compatibility patches.

* Original Fluidd-Pad extrusion-config page: submit the selected
  rotation_distance instead of the stale value loaded before the user picked
  DIY / Sprite Extruder / MK8.
* Expose the read-only runtime identity document on the existing HTTP UI
  surface without changing the stock vendor machine_version/OTA contract.
"""
import hashlib
from pathlib import Path

SPRITE_UI_REL = "usr/share/fluidd-pad/js/chunk-f2fa7d7e.5c8b7145.js"
SPRITE_OLD = b"rotation_distance:this.rotationDistanceValue"
SPRITE_NEW = b"rotation_distance:this.rotation_distance"
RUNTIME_STATUS_ROUTE = (
    "        location = /sonicpad/runtime-status {\n"
    "            default_type application/json;\n"
    "            alias /mnt/UDISK/sonicpad/state/runtime-identity.json;\n"
    '            add_header Cache-Control "no-store";\n'
    "        }\n\n"
)


def _sha(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def patch_sprite_ui(tree):
    path = Path(tree) / SPRITE_UI_REL
    if not path.is_file() or path.is_symlink():
        raise ValueError("original Fluidd-Pad extrusion-config chunk missing")
    before = path.read_bytes()
    if before.count(SPRITE_OLD) != 1:
        if before.count(SPRITE_NEW) == 1:
            return {"changed": False, "sha256": _sha(path), "role": "already-patched"}
        raise ValueError("unexpected Sprite UI rotation-distance expression count")
    after = before.replace(SPRITE_OLD, SPRITE_NEW, 1)
    path.write_bytes(after)
    path.chmod(0o755)
    return {
        "changed": True,
        "before_sha256": hashlib.sha256(before).hexdigest(),
        "sha256": _sha(path),
        "role": "selected rotation_distance now submitted",
    }


def add_runtime_status_route(tree):
    path = Path(tree) / "etc/nginx/nginx.conf"
    if not path.is_file():
        raise ValueError("nginx.conf missing")
    text = path.read_text(encoding="utf-8")
    if "location = /sonicpad/runtime-status" in text:
        return {"changed": False, "routes": text.count("location = /sonicpad/runtime-status")}
    anchor = (
        "        location / {\n"
        "            try_files $uri $uri/ /index.html;\n"
        "        }\n"
    )
    count = text.count(anchor)
    if count < 2:
        raise ValueError("expected port-80 and port-8000 nginx UI location blocks")
    text = text.replace(anchor, RUNTIME_STATUS_ROUTE + anchor)
    path.write_text(text, encoding="utf-8")
    return {"changed": True, "routes": text.count("location = /sonicpad/runtime-status")}


def apply_tree(tree):
    return {
        "schema": "sonicpad-phase3q-rc10-ui-patches/1",
        "ok": True,
        "sprite_ui": patch_sprite_ui(tree),
        "runtime_status_route": add_runtime_status_route(tree),
    }
