#!/usr/bin/env python3
"""Section-aware, backed-up Moonraker config warning migration (vendor Python).

Edits existing UDISK Moonraker configs in place only to neutralize options
that are invalid for the modern runtime:
  * removes [update_manager client ...] sections (they target absent/old web UIs)
  * sets enable_system_updates: False in [update_manager] (no OpenWrt updater)
  * comments out deprecated legacy keys that modern Moonraker warns about
Every other line, comment and setting is preserved. The original file is copied
to moonraker.conf.pre-rc2.bak once before the first change.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time

DEPRECATED = {
    "server": ("enable_debug_logging",),
    "file_manager": ("config_path", "log_path", "enable_inotify_warnings"),
    "database": ("database_path", "enable_database_debug"),
    "secrets": ("secrets_path",),
    "authorization": ("enabled",),
    "update_manager": ("enable_repo_debug",),
}
SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(?:[#;].*)?$")
OPTION_RE = re.compile(r"^(\s*)([^#;\s][^:=]*?)\s*[:=]")


def migrate_text(text):
    lines = text.splitlines(keepends=True)
    changed = False
    out = []
    section = None
    header = None
    body = []

    def flush():
        nonlocal changed, header, body
        if header is None:
            out.extend(body)
            return
        # Only legacy web-client sections are invalid in modern Moonraker.
        # Built-in updater subsections ([update_manager moonraker],
        # [update_manager klipper]) carry real user channel/refresh settings
        # and are valid v0.11 configuration; preserve them.
        if section.startswith("update_manager client "):
            changed = True
            out.append("# sonicpad-rc2: disabled obsolete section [%s]\n" % section)
            for line in body:
                out.append("# sonicpad-rc2: " + line if line.strip() else line)
            header = None
            body = []
            return
        out.append(header)
        if not header.endswith("\n"):
            out.append("\n")
        has_system_flag = any(
            (lambda m: m and m.group(2).strip().lower() == "enable_system_updates")
            (OPTION_RE.match(line)) for line in body)
        inserted = False
        if section == "update_manager" and not has_system_flag:
            out.append("enable_system_updates: False\n")
            changed = True
            inserted = True
        for line in body:
            om = OPTION_RE.match(line)
            if section in DEPRECATED and om and \
                    om.group(2).strip().lower() in DEPRECATED[section]:
                out.append("# sonicpad-rc2: " + line.lstrip())
                changed = True
                continue
            out.append(line)
        if section == "update_manager" and not has_system_flag and not inserted:
            out.append("enable_system_updates: False\n")
            changed = True
        header = None
        body = []

    for line in lines:
        m = SECTION_RE.match(line)
        if m:
            flush()
            section = m.group(1).strip()
            header = line
            body = []
            continue
        if header is None:
            out.append(line)
        else:
            body.append(line)
    flush()
    return "".join(out), changed


def migrate_file(path):
    path = Path(path)
    if not path.is_file():
        return {"path": str(path), "status": "absent"}
    original = path.read_text(encoding="utf-8")
    migrated, changed = migrate_text(original)
    if not changed:
        return {"path": str(path), "status": "unchanged"}
    backup = path.with_name(path.name + ".pre-rc2.bak")
    if not backup.exists():
        shutil.copy2(str(path), str(backup))
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_text(migrated, encoding="utf-8")
    os.replace(str(tmp), str(path))
    return {"path": str(path), "status": "migrated", "backup": str(backup)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--udisk", default="/mnt/UDISK")
    ap.add_argument("--state-dir", default="/mnt/UDISK/sonicpad/state")
    args = ap.parse_args(argv)
    udisk = Path(args.udisk)
    results = []
    errors = []
    for suffix in ("", "2", "3", "4"):
        cfg = udisk / ("printer_config" + suffix) / "moonraker.conf"
        try:
            results.append(migrate_file(cfg))
        except Exception as e:
            errors.append("%s: %s: %s" % (cfg, type(e).__name__, e))
    state_dir = Path(args.state_dir)
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "config-migration.json").write_text(json.dumps({
            "schema": "sonicpad-moonraker-config-migration/1",
            "time_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "results": results, "errors": errors,
        }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except Exception as e:
        errors.append("state write: %s" % e)
    print(json.dumps({"ok": not errors, "results": results,
                      "errors": errors}, indent=2, sort_keys=True))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
