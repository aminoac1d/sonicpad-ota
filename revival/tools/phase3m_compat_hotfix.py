#!/usr/bin/env python3
"""Build-time installer/verifier for Phase 3M Klipper parity compat.

Installs the Klipper compatibility loader (power-loss resume, M600/SWAP_RESUME)
into a rootfs tree, prepends its directory to the four Klipper init scripts'
PYTHONPATH, and ensures the current Qt legacy firmware adapter is present in
the tree.  It does not modify a live device and does not build an RC8 image.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat

HERE = Path(__file__).resolve().parent

KL_DIR_REL = "usr/lib/sonicpad/klipper_compat"
COMPAT_REL = KL_DIR_REL + "/phase3m_klipper_compat.py"
M2_COMPAT_REL = KL_DIR_REL + "/phase3m2_klipper_compat.py"
M2_TOOL_REL = KL_DIR_REL + "/phase3m2_tool.py"
SITECUSTOMIZE_REL = KL_DIR_REL + "/sitecustomize.py"
KLIPPER_INITS = [
    "etc/init.d/klipper_service",
    "etc/init.d/klipper_service.2",
    "etc/init.d/klipper_service.3",
    "etc/init.d/klipper_service.4",
]
ADAPTER_REL = "usr/lib/sonicpad/phase3f_qt_bridge_compat.py"
ADAPTER_SOURCE = HERE / "phase3f_qt_bridge_compat.py"
MARKER_REL = "etc/sonicpad-klipper-compat.json"
PYTHONPATH_PREFIX = "/usr/lib/sonicpad/klipper_compat:"
PYTHONPATH_ANCHOR = "PYTHONPATH=$CURRENT/site/guard:"


def sha_file(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def patch_klipper_init(text):
    """Prepend the compat dir once while preserving the original guard path."""
    if PYTHONPATH_PREFIX in text:
        return text, False
    if text.count(PYTHONPATH_ANCHOR) != 1:
        raise ValueError("Klipper init PYTHONPATH anchor not found exactly once")
    return text.replace(
        PYTHONPATH_ANCHOR,
        "PYTHONPATH=" + PYTHONPATH_PREFIX + "$CURRENT/site/guard:", 1), True


def _rootfs_runtime(tree):
    release = Path(tree) / "etc/sonicpad-release"
    try:
        lines = release.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ValueError("cannot derive rootfs runtime from etc/sonicpad-release: %s" % exc)
    for line in lines:
        if line.startswith("runtime="):
            value = line.split("=", 1)[1].strip()
            if value:
                return value
        if line.startswith("rootfs="):
            base = line.split("=", 1)[1].strip()
            if base.endswith("-rc7"):
                return "rc7"
            if base.endswith("-rc8"):
                return "rc8"
            if base.endswith("-rc9"):
                return "rc9"
            if base.endswith("-rc10"):
                return "rc10"
    raise ValueError(
        "etc/sonicpad-release must declare runtime=... or rootfs=...-rc7/-rc8/-rc9/-rc10")


def install_rootfs(tree, runtime=None):
    """Install into a rootfs tree; call BEFORE overlay.write_manifest."""
    tree = Path(tree)
    kl_dir = tree / KL_DIR_REL
    kl_dir.mkdir(parents=True, exist_ok=True)
    for src, rel in (
        (HERE / "phase3m_klipper_compat.py", COMPAT_REL),
        (HERE / "phase3m2_klipper_compat.py", M2_COMPAT_REL),
        (HERE / "phase3m2_tool.py", M2_TOOL_REL),
        (HERE / "phase3m_klipper_sitecustomize.py", SITECUSTOMIZE_REL),
    ):
        dest = tree / rel
        shutil.copy2(str(src), str(dest))
        dest.chmod(0o644)
    for rel in KLIPPER_INITS:
        path = tree / rel
        if not path.is_file():
            raise ValueError("Klipper init missing: " + rel)
        text, changed = patch_klipper_init(path.read_text(encoding="utf-8"))
        if changed:
            path.write_text(text, encoding="utf-8")
            path.chmod(stat.S_IMODE(path.stat().st_mode) | 0o755)
    # Resolve source/live Qt-adapter drift at the build boundary: the current
    # repo source (with the F103 64 KiB fix) is what any new candidate carries.
    adapter = tree / ADAPTER_REL
    adapter.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(ADAPTER_SOURCE), str(adapter))
    adapter.chmod(0o644)
    runtime = runtime or _rootfs_runtime(tree)
    marker = tree / MARKER_REL
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(
        "{\n"
        "  \"schema\": \"sonicpad-klipper-compat-requirement/1\",\n"
        "  \"runtime\": %s,\n"
        "  \"required_modules\": [\"gcode_move\", \"pause_resume\", \"virtual_sdcard\"],\n"
        "  \"note\": \"Verified by health_supervisor when this rootfs runtime is active; fallback releases are exempt\"\n"
        "}\n" % json.dumps(runtime), encoding="utf-8")
    marker.chmod(0o644)
    result = verify_rootfs(tree, runtime=runtime)
    if not result["ok"]:
        raise ValueError("Phase 3M compatibility verification failed: %r" % result)
    return result


def verify_rootfs(tree, runtime=None):
    tree = Path(tree)
    rows = {}
    ok = True
    expected = {
        COMPAT_REL: sha_file(HERE / "phase3m_klipper_compat.py"),
        M2_COMPAT_REL: sha_file(HERE / "phase3m2_klipper_compat.py"),
        M2_TOOL_REL: sha_file(HERE / "phase3m2_tool.py"),
        SITECUSTOMIZE_REL: sha_file(HERE / "phase3m_klipper_sitecustomize.py"),
        ADAPTER_REL: sha_file(ADAPTER_SOURCE),
    }
    for rel, expected_sha in expected.items():
        p = tree / rel
        row = {"exists": p.is_file(),
               "sha256": sha_file(p) if p.is_file() else None,
               "expected_sha256": expected_sha}
        row["ok"] = bool(row["exists"] and row["sha256"] == expected_sha)
        rows[rel] = row
        ok = ok and row["ok"]
    for rel in KLIPPER_INITS:
        p = tree / rel
        row = {"exists": p.is_file()}
        if row["exists"]:
            text = p.read_text(encoding="utf-8")
            row["prefix_count"] = text.count(PYTHONPATH_PREFIX)
            row["guard_count"] = text.count("$CURRENT/site/guard:")
            row["ok"] = (row["prefix_count"] == 1 and
                         row["guard_count"] == 1 and
                         text.count(PYTHONPATH_ANCHOR) == 0)
        else:
            row["ok"] = False
        rows[rel] = row
        ok = ok and row["ok"]
    marker = tree / MARKER_REL
    marker_row = {"exists": marker.is_file()}
    if marker_row["exists"]:
        try:
            doc = json.loads(marker.read_text(encoding="utf-8"))
            marker_row["schema_ok"] = (
                doc.get("schema") == "sonicpad-klipper-compat-requirement/1")
            marker_row["runtime"] = doc.get("runtime")
            marker_row["ok"] = bool(
                marker_row["schema_ok"] and doc.get("runtime") and
                (runtime is None or doc.get("runtime") == runtime))
        except Exception:
            marker_row["ok"] = False
    else:
        marker_row["ok"] = False
    rows[MARKER_REL] = marker_row
    ok = ok and marker_row["ok"]
    return {"ok": ok, "files": rows}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=["install-tree", "verify-tree"])
    ap.add_argument("--tree", required=True)
    args = ap.parse_args(argv)
    if args.command == "install-tree":
        result = install_rootfs(args.tree)
    else:
        result = verify_rootfs(args.tree)
    import json
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
