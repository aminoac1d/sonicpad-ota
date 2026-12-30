#!/usr/bin/env python3
"""Sanity scan of an RC2 rootfs tree for host/private data leakage patterns."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import time

PATTERNS = {
 "build_workspace_path": re.compile(rb"/mnt/h/Ai projects|/root/phase3[a-z0-9]+-|phase3d-lab|phase3c-lab|phase3f-rc4-build|phase3f-build|SonicPad-private"),
    "host_user_or_machine": re.compile(rb"Revision-PC|C:\\\\Users\\\\Revi|/home/Revi", re.I),
    "lab_fixture_serial": re.compile(rb"UI-LAB-RC2-0001|fixture-instance-"),
    "private_key": re.compile(rb"BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY"),
    "deepseek_key_or_host": re.compile(rb"deepseek", re.I),
    "dotenv_or_token": re.compile(rb"API_KEY\s*=\s*[A-Za-z0-9]{16,}|token=[A-Z0-9]{20,}"),
}
SKIP_DIRS = {"proc", "sys", "dev"}
MAX_BYTES = 4 * 1024 * 1024


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rootfs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-hits", type=int, default=5)
    args = ap.parse_args(argv)
    root = Path(args.rootfs)
    hits = {k: [] for k in PATTERNS}
    files = 0
    scanned = 0
    skipped_large = 0
    for base, dirs, names in os.walk(root):
        relbase = Path(base).relative_to(root)
        if relbase.parts and relbase.parts[0] in SKIP_DIRS:
            dirs[:] = []
            continue
        for name in names:
            path = Path(base) / name
            if path.is_symlink() or not path.is_file():
                continue
            files += 1
            try:
                size = path.stat().st_size
                if size > MAX_BYTES:
                    skipped_large += 1
                    continue
                data = path.read_bytes()
            except OSError:
                continue
            scanned += 1
            for key, rx in PATTERNS.items():
                if len(hits[key]) >= args.max_hits:
                    continue
                m = rx.search(data)
                if m:
                    hits[key].append({"path": str(path.relative_to(root)),
                                      "offset": m.start(),
                                      "sample_len": len(m.group(0))})
    # Known stock vendor/library strings that match generic patterns but are
    # not containing any caller-supplied secret: PEM header constants in the
    # stock cryptography/Qt/glib libraries and the word "deepseek" is not used
    # at all after removing the broad sk- token regex.
    benign_rule = {
        "private_key": ("cryptography/hazmat/primitives/serialization/ssh.py",
                        "cryptography/hazmat/primitives/serialization/__pycache__/ssh.",
                        "libgio-2.0", "libQt5Network", "libgnutls"),
        "deepseek_key_or_host": ("Django-2.2.dist-info/RECORD",),
    }
    benign = {}
    unresolved = {}
    for key, entries in hits.items():
        benign[key] = [e for e in entries
                       if any(b in e["path"] for b in benign_rule.get(key, ()))]
        unresolved[key] = [e for e in entries if e not in benign[key]]
    unresolved_total = sum(len(v) for v in unresolved.values())
    result = {
        "schema": "sonicpad-phase3d-release-scan/1",
        "rootfs": str(root),
        "scanned_files": scanned,
        "total_files": files,
        "skipped_large": skipped_large,
        "patterns": sorted(PATTERNS),
        "hit_counts": {k: len(v) for k, v in hits.items()},
        "benign_stock_hit_counts": {k: len(v) for k, v in benign.items()},
        "unresolved_hit_counts": {k: len(v) for k, v in unresolved.items()},
        "hits": hits,
        "unresolved_hits": unresolved,
        "known_benign": {
            "private_key": "stock cryptography ssh.py PEM format constants; stock Qt/glib/gnutls binaries",
            "deepseek_key_or_host": "stock Django RECORD line; no credential/key pattern",
        },
        "ok": unresolved_total == 0,
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "limitations": [
            "scan covers regular files up to 4 MiB and case-sensitive patterns except host_user_or_machine",
            "no entropy/secret-classifier was run; stock vendor binaries/libraries may contain generic colliding strings",
            "files larger than the limit and symlinks are counted but not content-scanned",
        ],
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                              encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if unresolved_total == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
