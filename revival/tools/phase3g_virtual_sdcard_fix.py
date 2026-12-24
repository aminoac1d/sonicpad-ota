#!/usr/bin/env python3
"""Reconcile Klipper virtual_sdcard paths with the Creality upload directory.

The original Creality UI and Moonraker expose the shared, writable G-code
root as ``/mnt/UDISK/.crealityprint/upload``.  The legacy runtime shipped a
slot-1 ``cx_printer.cfg`` pointing Klipper at ``/root/printer_data/gcodes``,
so uploads landed somewhere Klipper could not read and Moonraker warned about
the mismatch.  This tool fixes all four slot configs persistently, seeds the
missing slot helper files, repairs the ``/root/gcode_files`` symlink, and
updates the common default template.  Existing G-code files and all other
config text are preserved byte-for-byte except for the virtual_sdcard path.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import time

SLOT_DIRS = ("printer_config", "printer_config2", "printer_config3", "printer_config4")
UPLOAD_REL = ".crealityprint/upload"
UPLOAD_ROOT_REL = "root/gcode_files"
DEFAULT_CX_REL = "usr/share/klipper-brain/printer_config/config/cx_printer.cfg"
DEFAULT_SLOT_CONFIG_REL = "usr/share/klipper-brain/printer_config%s/config/cx_printer.cfg"


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    return sha256_bytes(Path(path).read_bytes())


def canonical_path(udisk_device):
    return udisk_device.rstrip("/") + "/" + UPLOAD_REL


def _host(root, device_path):
    return Path(root) / device_path.lstrip("/")


def _rewrite_cx(text, canonical):
    """Update/insert [virtual_sdcard] path while preserving other content."""
    lines = text.splitlines(keepends=True)
    out = []
    in_vsd = False
    saw_vsd = False
    section_has_path = False
    changed = False

    def flush_missing_path():
        nonlocal section_has_path, changed
        if in_vsd and not section_has_path:
            if out and not out[-1].endswith(("\n", "\r")):
                out[-1] += "\n"
            out.append("path: %s\n" % canonical)
            section_has_path = True
            changed = True

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            flush_missing_path()
            in_vsd = stripped.lower() == "[virtual_sdcard]"
            saw_vsd = saw_vsd or in_vsd
            section_has_path = False
            out.append(line)
            continue
        if in_vsd and stripped and not stripped.startswith(("#", ";")):
            # Klipper accepts both "path: value" and "path = value".
            import re
            if re.match(r"^\s*path\s*[:=]", line):
                desired = "path: %s" % canonical
                ending = "\n" if line.endswith("\n") else ""
                actual = line.rstrip("\r\n")
                if actual.strip() == desired:
                    out.append(line)
                else:
                    out.append(desired + ending)
                    changed = True
                section_has_path = True
                continue
        out.append(line)
    flush_missing_path()
    if not saw_vsd:
        if out and not out[-1].endswith(("\n", "\r")):
            out[-1] += "\n"
        if out and out[-1].strip():
            out.append("\n")
        out.append("[virtual_sdcard]\n")
        out.append("path: %s\n" % canonical)
        changed = True
    return "".join(out), changed


def _atomic_write(path, data, mode):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".vd-fix-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, str(path))
    finally:
        try:
            if os.path.exists(tmp):
                os.unlink(tmp)
        except OSError:
            pass


def _backup_file(backup_root, rel, host_path, mode):
    if backup_root is not None and host_path.exists():
        dest = Path(backup_root) / "files" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(host_path.read_bytes())
        os.chmod(str(dest), mode)


def _snapshot_gcodes(upload_host):
    rows = []
    if not upload_host.is_dir():
        return rows
    for p in sorted(upload_host.rglob("*")):
        if p.is_file():
            rows.append({"rel": str(p.relative_to(upload_host)),
                         "bytes": p.stat().st_size, "sha256": sha256_file(p)})
    return rows


def apply(root="/", udisk="/mnt/UDISK", backup_root=None, quiet=False):
    root = str(root)
    udisk_device = udisk.rstrip("/") or "/mnt/UDISK"
    udisk_host = _host(root, udisk_device)
    upload_host = udisk_host / UPLOAD_REL
    canonical = canonical_path(udisk_device)
    upload_host.mkdir(parents=True, exist_ok=True)
    before_files = _snapshot_gcodes(upload_host)
    if backup_root is None:
        backup_root = str(udisk_host / "sonicpad/hotfix" /
                          ("virtual-sdcard-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())))
    rows = []
    changed = False

    def ensure_backup_root():
        nonlocal backup_root
        Path(backup_root).mkdir(parents=True, exist_ok=True)

    # The explicit slot config files (slots 2-4 may have none yet).
    targets = []
    for slot, name in enumerate(SLOT_DIRS, 1):
        targets.append((str(udisk_host / name / "cx_printer.cfg"),
                        "%s/%s/cx_printer.cfg" % (udisk_device.lstrip("/"), name)))
    # Common default template used when the UI installs a printer config.
    targets.append((str(_host(root, DEFAULT_CX_REL)), DEFAULT_CX_REL))

    for host_path_s, rel in targets:
        host_path = Path(host_path_s)
        existed = host_path.is_file()
        original = host_path.read_bytes() if existed else b""
        old_mode = stat.S_IMODE(host_path.stat().st_mode) if existed else 0o644
        old_text = original.decode("utf-8", "replace") if existed else ""
        new_text, text_changed = _rewrite_cx(old_text, canonical)
        if not existed or text_changed:
            ensure_backup_root()
            if existed:
                _backup_file(Path(backup_root), rel, host_path, old_mode)
            _atomic_write(host_path, new_text.encode("utf-8"), old_mode if existed else 0o644)
            rows.append({"rel": rel, "existed": existed, "changed": True,
                         "old_sha256": sha256_bytes(original) if existed else None,
                         "new_sha256": sha256_bytes(new_text.encode("utf-8"))})
            changed = True
        else:
            rows.append({"rel": rel, "existed": existed, "changed": False,
                         "old_sha256": sha256_bytes(original) if existed else None,
                         "new_sha256": sha256_bytes(original) if existed else None})

    # Repair/create the legacy /root/gcode_files symlink without destroying a
    # regular directory or file if someone deliberately placed one there.
    link_host = _host(root, UPLOAD_ROOT_REL)
    link_target = None
    link_state = None
    if link_host.is_symlink():
        link_target = os.readlink(str(link_host))
        normalized = os.path.normpath(link_target)
        if normalized != canonical:
            ensure_backup_root()
            Path(backup_root, "links").mkdir(parents=True, exist_ok=True)
            Path(backup_root, "links", "gcode_files.target").write_text(link_target, encoding="utf-8")
            link_host.unlink()
            link_host.symlink_to(canonical)
            link_state = "replaced"
            changed = True
            rows.append({"rel": UPLOAD_ROOT_REL, "kind": "symlink", "existed": True,
                         "old_target": link_target, "new_target": canonical, "changed": True})
        else:
            link_state = "unchanged"
    elif link_host.exists():
        link_state = "conflict-kept"
        link_target = str(link_host)
    else:
        link_host.parent.mkdir(parents=True, exist_ok=True)
        link_host.symlink_to(canonical)
        link_state = "created"
        changed = True
        rows.append({"rel": UPLOAD_ROOT_REL, "kind": "symlink", "existed": False,
                     "old_target": None, "new_target": canonical, "changed": True})

    after_files = _snapshot_gcodes(upload_host)
    manifest = {
        "schema": "sonicpad-phase3g-virtual-sdcard-fix/1",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "root": root, "udisk": udisk_device, "canonical_upload_path": canonical,
        "gcode_files_symlink": link_state,
        "gcode_files_before": before_files,
        "gcode_files_after": after_files,
        "gcode_files_preserved": before_files == after_files,
        "rows": rows,
    }
    if changed:
        ensure_backup_root()
        (Path(backup_root) / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        manifest["backup_root"] = backup_root
    result = {"ok": True, "changed": changed, "backup_root": backup_root if changed else None,
              "canonical_upload_path": canonical, "gcode_files_symlink": link_state,
              "gcode_files_preserved": manifest["gcode_files_preserved"],
              "rows": rows, "verify": verify(root, udisk_device)}
    if not quiet:
        return result
    return result


def _cx_has_canonical(text, canonical):
    in_vsd = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_vsd = s.lower() == "[virtual_sdcard]"
            continue
        if in_vsd and s.startswith("path"):
            parts = s.replace("=", ":", 1).split(":", 1)
            if len(parts) == 2 and parts[1].strip() == canonical:
                return True
    return False


def verify(root="/", udisk="/mnt/UDISK"):
    root = str(root)
    udisk_device = udisk.rstrip("/") or "/mnt/UDISK"
    canonical = canonical_path(udisk_device)
    upload_host = _host(root, udisk_device) / UPLOAD_REL
    files = []
    files.append({"rel": UPLOAD_REL, "ok": upload_host.is_dir(),
                  "path": str(upload_host)})
    for slot, name in enumerate(SLOT_DIRS, 1):
        rel = "%s/%s/cx_printer.cfg" % (udisk_device.lstrip("/"), name)
        p = _host(root, rel)
        try:
            ok = p.is_file() and _cx_has_canonical(p.read_text("utf-8"), canonical)
            files.append({"rel": rel, "ok": ok, "sha256": sha256_file(p) if p.is_file() else None})
        except Exception as exc:
            files.append({"rel": rel, "ok": False, "reason": str(exc)})
    p = _host(root, DEFAULT_CX_REL)
    try:
        ok = p.is_file() and _cx_has_canonical(p.read_text("utf-8"), canonical)
        files.append({"rel": DEFAULT_CX_REL, "ok": ok, "sha256": sha256_file(p) if p.is_file() else None})
    except Exception as exc:
        files.append({"rel": DEFAULT_CX_REL, "ok": False, "reason": str(exc)})
    link = _host(root, UPLOAD_ROOT_REL)
    try:
        ok = link.is_symlink() and os.path.normpath(os.readlink(str(link))) == canonical
        files.append({"rel": UPLOAD_ROOT_REL, "ok": ok,
                      "target": os.readlink(str(link)) if link.is_symlink() else None})
    except Exception as exc:
        files.append({"rel": UPLOAD_ROOT_REL, "ok": False, "reason": str(exc)})
    return {"ok": all(f["ok"] for f in files), "files": files,
            "canonical_upload_path": canonical}


def rollback(root, backup_root):
    manifest = json.loads((Path(backup_root) / "manifest.json").read_text("utf-8"))
    for row in manifest["rows"]:
        if not row.get("changed"):
            continue
        rel = row["rel"]
        target = _host(root, rel)
        if row.get("kind") == "symlink":
            if target.is_symlink() or target.exists():
                if target.is_dir() and not target.is_symlink():
                    continue
                target.unlink()
            if row.get("existed"):
                target.symlink_to(row["old_target"])
        elif row.get("existed"):
            backup = Path(backup_root) / "files" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                mode = stat.S_IMODE(target.stat().st_mode)
            except OSError:
                mode = 0o644
            _atomic_write(target, backup.read_bytes(), mode)
        else:
            if target.exists() or target.is_symlink():
                target.unlink()
    return {"ok": True, "restored_rows": len(manifest["rows"])}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("apply", "verify", "rollback"))
    ap.add_argument("--root", default="/")
    ap.add_argument("--udisk", default="/mnt/UDISK")
    ap.add_argument("--backup-root", default=None)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    if args.action == "apply":
        result = apply(args.root, args.udisk, args.backup_root, args.quiet)
    elif args.action == "verify":
        result = verify(args.root, args.udisk)
    else:
        if not args.backup_root:
            ap.error("--backup-root is required for rollback")
        result = rollback(args.root, args.backup_root)
    if not args.quiet:
        print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
