#!/usr/bin/env python3
"""Generate Phase 2D pins.json from the reviewed branch files."""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def entry(source, target):
    p = os.path.join(REPO, source.replace("/", os.sep))
    if not os.path.isfile(p):
        raise SystemExit("missing source file: %s" % source)
    return {"source_path": source, "target_path": target,
            "bytes": os.path.getsize(p), "sha256": sha256(p)}


def main():
    files = []
    mcu_root = os.path.join(REPO, "mcu_builder")
    for dp, dn, fs in os.walk(mcu_root):
        dn[:] = sorted(d for d in dn if d != "__pycache__")
        for f in sorted(fs):
            if f.endswith((".pyc", ".pyo")):
                continue
            src = os.path.join(dp, f)
            rel = os.path.relpath(src, REPO).replace(os.sep, "/")
            if rel.startswith("mcu_builder/bin/"):
                target = "builder/bin/" + rel[len("mcu_builder/bin/"):]
            else:
                target = "builder/" + rel
            files.append(entry(rel, target))
    files.append(entry("tests/phase2b/configs/stm32f401-64k-usart1.config",
                       "config/stm32f401-64k-usart1.config"))
    files.append(entry("tests/phase2d/phase2d-bad.config", "config/phase2d-bad.config"))
    for name in ("phase2d_ownership.py", "phase2d_monitor.py", "phase2d_worker.py",
                 "phase2d_bootstrap.py", "phase2d_host.py", "generate_phase2d_pins.py"):
        files.append(entry("tools/phase2d_native_builder/" + name, "scripts/" + name))
    files.append(entry("tools/c3_physical_update_check.sh",
                       "scripts/c3_physical_update_check.sh"))
    pins = {
        "schema": "sonicpad-phase2d-pins/1",
        "source": {
            "release": "v0.14.0",
            "commit": "c9559fa04ec6b11fb1a9a1610903546319fcf310",
            "archive_sha256": "ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03",
        },
        "runtime_archive": {
            "bytes": 77090213,
            "sha256": "b2798837d0854763015609b447a5ea449d5569f7aed3981ede9ba92ae7adbe11",
        },
        "runtime_python": {
            "target_path": "runtime/sonicpad-runtime/python/bin/python3.12",
            "bytes": 45841129,
            "sha256": "3f586c9162b48998394204cd1f95c5fcdcedc5aa0a250130691779804a39d202",
        },
        "files": files,
    }
    with open(os.path.join(HERE, "pins.json"), "w", encoding="utf-8") as f:
        json.dump(pins, f, indent=2, sort_keys=True)
        f.write("\n")
    print("pinned %d files" % len(files))


if __name__ == "__main__":
    main()
