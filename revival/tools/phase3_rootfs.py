#!/usr/bin/env python3
"""Assemble the Phase 3C RC1 SquashFS rootfs from official 1.0.6.54.20.

No device or network access. The official extraction is cloned, the vendor
Klipper/Moonraker Python environments are replaced by the versioned release
seed, stable service/update assets are installed, original init scripts are
retargeted to the active release, and nginx routes the original MCU
Generate/Export calls to the local builder and targeting proxy.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
ASSETS = HERE / "phase3_assets"
REMOVE_TREES = (
    "usr/share/klippy-env",
    "usr/share/moonraker",
    "usr/share/moonraker-env",
)
KEEP_KLIPPER = (".config", "out/klipper.bin", "out/klipper.elf.hex")
KEEP_KLIPPER_DIRS = ("config", "docs")
BUILDER_LOCATIONS = """        location ^~ /api/feedback/update_klipper_bin {
            proxy_pass http://127.0.0.1:8070;
            proxy_http_version 1.1;
            proxy_set_header Host $http_host;
            proxy_read_timeout 3600s;
        }
        location ^~ /settings/printer/bin {
            proxy_pass http://127.0.0.1:8070;
            proxy_http_version 1.1;
            proxy_set_header Host $http_host;
            proxy_read_timeout 3600s;
        }
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(args):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if p.returncode != 0:
        raise RuntimeError("command failed: %r\n%s" %
                           (args, p.stdout.decode("utf-8", "replace")[-2000:]))
    return p.stdout.decode("utf-8", "replace")


def clone_tree(official, tree):
    require(official.is_dir() and not official.is_symlink(), "invalid official rootfs")
    require(tree.parent.is_dir(), "tree parent missing")
    require(not os.path.lexists(tree), "tree destination already exists")
    tree.mkdir()
    run(["cp", "-a", str(official) + "/.", str(tree)])
    tmpdir = tree / "tmp"
    require(not tmpdir.is_dir() or not any(tmpdir.iterdir()),
            "official rootfs tmp is not empty; clean extraction artifacts first")


def remove_vendor_runtime(tree):
    for rel in REMOVE_TREES:
        p = tree / rel
        if p.is_dir():
            shutil.rmtree(p)
    klipper = tree / "usr/share/klipper"
    kept = {}
    for rel in KEEP_KLIPPER:
        p = klipper / rel
        if p.is_file():
            kept[rel] = (p.read_bytes(), p.stat().st_mode & 0o777)
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        kept_dirs = []
        for name in KEEP_KLIPPER_DIRS:
            src = klipper / name
            if src.is_dir():
                shutil.copytree(src, temp / name, symlinks=True)
                kept_dirs.append(name)
        if klipper.is_dir():
            shutil.rmtree(klipper)
        if kept:
            for rel, (data, mode) in kept.items():
                p = klipper / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
                p.chmod(mode)
        for name in kept_dirs:
            shutil.copytree(temp / name, klipper / name, symlinks=True)


def install_assets(tree):
    for src in sorted(ASSETS.rglob("*")):
        if not src.is_file():
            continue
        if "__pycache__" in src.parts or src.suffix in (".pyc", ".pyo"):
            continue
        rel = src.relative_to(ASSETS)
        dest = tree / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        mode = 0o644
        if "etc/init.d" in str(rel).replace("\\", "/") or str(rel).startswith("usr/bin/"):
            mode = 0o755
        elif str(rel).endswith(".sh") or str(rel).endswith("health_supervisor.py"):
            mode = 0o755
        dest.chmod(mode)
    libdir = tree / "usr/lib/sonicpad"
    libdir.mkdir(parents=True, exist_ok=True)
    for name in ("phase3_release.py", "c3_lifecycle.py", "phase3_runtime_manager.py"):
        src = HERE / name
        require(src.is_file(), "missing runtime manager module: " + name)
        dest = libdir / name
        shutil.copy2(src, dest)
        dest.chmod(0o644)


def patch_one_init(path, is_moonraker):
    text = path.read_text(encoding="utf-8")
    require("USE_PROCD=1\n" in text, "unexpected init script: " + str(path))
    if "CURRENT=/mnt/UDISK/sonicpad/current\n" not in text:
        text = text.replace("USE_PROCD=1\n",
                            "USE_PROCD=1\nCURRENT=/mnt/UDISK/sonicpad/current\n", 1)
    old_prog = ("PROG=/usr/share/moonraker-env/bin/python" if is_moonraker
                else "PROG=/usr/share/klippy-env/bin/python")
    require(text.count(old_prog) == 1, "unexpected PROG in " + str(path))
    text = text.replace(old_prog, "PROG=$CURRENT/python/bin/python3.12")
    old_env = "procd_set_param env HOME=/root"
    require(text.count(old_env) == 1, "unexpected env line in " + str(path))
    if is_moonraker:
        new_env = ("procd_set_param env HOME=/root PATH=/usr/sbin:/usr/bin:/sbin:/bin "
                   "PYTHONPATH=$CURRENT/site/guard:$CURRENT/site/moonraker:$CURRENT/moonraker "
                   "LD_LIBRARY_PATH=$CURRENT/lib:/lib:/usr/lib "
                   "PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1")
        old_script = "/usr/share/moonraker/moonraker/moonraker.py"
        new_script = "$CURRENT/moonraker/moonraker/moonraker.py"
    else:
        new_env = ("procd_set_param env HOME=/root PATH=/usr/sbin:/usr/bin:/sbin:/bin "
                   "PYTHONPATH=$CURRENT/site/guard:$CURRENT/site/klipper:$CURRENT/site/python-can "
                   "LD_LIBRARY_PATH=$CURRENT/lib:/lib:/usr/lib "
                   "PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1")
        old_script = "/usr/share/klipper/klippy/klippy.py"
        new_script = "$CURRENT/klipper/klippy/klippy.py"
    text = text.replace(old_env, new_env)
    require(old_script in text, "unexpected script path in " + str(path))
    text = text.replace(old_script, new_script)
    if is_moonraker:
        old_cmd = "$CURRENT/moonraker/moonraker/moonraker.py -c "
        new_cmd = "$CURRENT/moonraker/moonraker/moonraker.py -d /mnt/UDISK -c "
        require(text.count(old_cmd) == 1, "unexpected Moonraker command in " + str(path))
        text = text.replace(old_cmd, new_cmd)
    if "procd_set_param respawn" not in text:
        require(text.count("    procd_open_instance\n") == 1,
                "unexpected instance block in " + str(path))
        text = text.replace("    procd_open_instance\n",
                            "    procd_open_instance\n    procd_set_param respawn\n", 1)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def patch_init_scripts(tree):
    initdir = tree / "etc/init.d"
    for name in ("moonraker_service", "moonraker_service.2",
                 "moonraker_service.3", "moonraker_service.4"):
        patch_one_init(initdir / name, True)
    for name in ("klipper_service", "klipper_service.2",
                 "klipper_service.3", "klipper_service.4"):
        patch_one_init(initdir / name, False)


def server_blocks(text):
    lines = text.splitlines(keepends=True)
    blocks = []
    depth = 0
    start = None
    for i, line in enumerate(lines):
        if start is None:
            if re.match(r"^\s*server\s*\{\s*$", line):
                start = i
                depth = 1
            continue
        depth += line.count("{") - line.count("}")
        if depth == 0:
            blocks.append((start, i + 1))
            start = None
    return lines, blocks


def patch_settings_block(block):
    lines = block.splitlines(keepends=True)
    idx = None
    for i, line in enumerate(lines):
        if re.match(r"^\s*location\s+/settings\s*\{\s*$", line):
            idx = i
            break
    require(idx is not None, "nginx /settings block missing")
    depth = 0
    end = None
    for j in range(idx, len(lines)):
        depth += lines[j].count("{") - lines[j].count("}")
        if j > idx and depth == 0:
            end = j
            break
    require(end is not None, "nginx /settings block is unbalanced")
    opening = lines[idx]
    indent = opening[:len(opening) - len(opening.lstrip())]
    body = "".join(lines[idx + 1:end])
    require("proxy_pass http://127.0.0.1:8004;" in body,
            "nginx /settings upstream is not the stock Django backend")
    body = body.replace("proxy_pass http://127.0.0.1:8004;",
                        "proxy_pass http://127.0.0.1:8005;")
    host_line = indent + "    proxy_set_header Host $http_host;\n"
    if "proxy_set_header Host $http_host;" not in body:
        body = host_line + body
    return ("".join(lines[:idx]) + BUILDER_LOCATIONS + opening + body +
            "".join(lines[end:]))


def patch_moonraker_configs(tree):
    base = tree / "usr/share/klipper-brain"
    for name in ("printer_config", "printer_config2", "printer_config3",
                 "printer_config4"):
        path = base / name / "moonraker.conf"
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        text = re.sub(r"(?ms)^\[update_manager client fluidd\][ \t]*\n.*?(?=^\[|\Z)",
                      "", text)
        if "enable_system_updates" not in text:
            text = text.replace("[update_manager]\nenable_auto_refresh: False\n",
                                "[update_manager]\nenable_auto_refresh: False\n"
                                "enable_system_updates: False\n", 1)
        require("[update_manager]" in text and "enable_system_updates: False" in text,
                "unexpected Moonraker config: " + str(path))
        path.write_text(text, encoding="utf-8")


def patch_nginx(tree):
    path = tree / "etc/nginx/nginx.conf"
    text = path.read_text(encoding="utf-8")
    lines, blocks = server_blocks(text)
    targets = []
    for start, end in blocks:
        block_text = "".join(lines[start:end])
        if re.search(r"(?m)^\s*listen\s+80\s*;", block_text) or \
                re.search(r"(?m)^\s*listen\s+8000\b", block_text):
            targets.append((start, end))
    require(len(targets) >= 2, "nginx port 80/8000 server blocks not found")
    # Apply from the end so line indices remain stable.
    for start, end in reversed(targets):
        block = "".join(lines[start:end])
        block = patch_settings_block(block)
        lines[start:end] = block.splitlines(keepends=True)
    path.write_text("".join(lines), encoding="utf-8")


def add_rc_symlinks(tree):
    rcd = tree / "etc/rc.d"
    services = {
        "sonicpad-runtime": (54, 10),
        "sonicpad-builder": (56, 10),
        "sonicpad-routing-proxy": (56, 10),
        "sonicpad-health": (57, 10),
    }
    for name, (start, stop) in services.items():
        for prefix, value in (("S", start), ("K", stop)):
            link = rcd / ("%s%02d%s" % (prefix, value, name))
            if os.path.lexists(link):
                link.unlink()
            os.symlink("../init.d/" + name, link)


def install_seed(tree, archive, version):
    seed_dir = tree / "usr/share/sonicpad-runtime"
    seed_dir.mkdir(parents=True, exist_ok=True)
    seed_name = "sonicpad-release-%s.tar.gz" % version
    dest = seed_dir / seed_name
    shutil.copy2(archive, dest)
    digest = sha256_file(dest)
    (seed_dir / (seed_name + ".sha256")).write_text(digest + "\n", encoding="utf-8")
    (tree / "etc/sonicpad-release").write_text(
        "rootfs=1.0.6.54.21-rc1\nruntime=%s\nbase=1.0.6.54.20\n" % version,
        encoding="ascii")
    return digest


KEY_FILES = (
    "etc/init.d/sonicpad-runtime", "etc/init.d/sonicpad-builder",
    "etc/init.d/sonicpad-routing-proxy", "etc/init.d/sonicpad-health",
    "etc/init.d/moonraker_service", "etc/init.d/klipper_service",
    "etc/nginx/nginx.conf", "etc/sonicpad-release",
    "usr/bin/sonicpad-release",
)


def build_manifest(tree, args, seed_sha, release_sha, release_version):
    manifest = {
        "schema": "sonicpad-phase3c-rc1-rootfs/1",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "base": "Creality SonicPad 1.0.6.54.20 official rootfs extraction",
        "release_version": release_version,
        "release_archive_sha256": release_sha,
        "seed_archive_sha256": seed_sha,
        "removed_trees": list(REMOVE_TREES),
        "vendor_klipper_compatibility_files": [
            p for p in KEEP_KLIPPER if (tree / "usr/share/klipper" / p).is_file()],
        "vendor_klipper_compatibility_dirs": [
            p for p in KEEP_KLIPPER_DIRS
            if (tree / "usr/share/klipper" / p).is_dir()],
        "patched_services": [
            "moonraker_service", "moonraker_service.2", "moonraker_service.3",
            "moonraker_service.4", "klipper_service", "klipper_service.2",
            "klipper_service.3", "klipper_service.4"],
        "new_services": ["sonicpad-runtime", "sonicpad-builder",
                         "sonicpad-routing-proxy", "sonicpad-health"],
        "nginx": "port 80 and 8000 /settings -> proxy 8005; builder routes -> 8070; Host forwarded",
        "files": {},
    }
    for rel in KEY_FILES:
        p = tree / rel
        if p.is_file():
            manifest["files"][rel] = {"bytes": p.stat().st_size,
                                      "sha256": sha256_file(p)}
    for name in ("phase3_release.py", "c3_lifecycle.py",
                 "phase3_runtime_manager.py", "health_supervisor.py"):
        p = tree / "usr/lib/sonicpad" / name
        manifest["files"]["usr/lib/sonicpad/" + name] = {
            "bytes": p.stat().st_size, "sha256": sha256_file(p)}
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--official-rootfs", type=Path, required=True,
                    help="official 1.0.6.54.20 rootfs extraction (tmp must be empty)")
    ap.add_argument("--release-archive", type=Path, required=True)
    ap.add_argument("--release-version", default="rc1")
    ap.add_argument("--tree", type=Path, required=True)
    ap.add_argument("--squashfs", type=Path)
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    archive = args.release_archive.resolve()
    require(archive.is_file(), "release archive missing")
    release_sha = sha256_file(archive)
    require(args.tree.is_absolute(), "tree path must be absolute")
    clone_tree(args.official_rootfs.resolve(), args.tree)
    remove_vendor_runtime(args.tree)
    install_assets(args.tree)
    patch_init_scripts(args.tree)
    patch_moonraker_configs(args.tree)
    patch_nginx(args.tree)
    add_rc_symlinks(args.tree)
    seed_sha = install_seed(args.tree, archive, args.release_version)
    manifest = build_manifest(args.tree, args, seed_sha, release_sha,
                              args.release_version)
    manifest["tree"] = str(args.tree)
    if args.squashfs:
        out = args.squashfs.resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(out):
            require(args.force, "squashfs output exists; use --force")
            out.unlink()
        run(["mksquashfs", str(args.tree), str(out), "-comp", "gzip",
             "-b", "262144", "-noappend", "-no-progress", "-quiet"])
        manifest["squashfs"] = {
            "path": str(out), "bytes": out.stat().st_size,
            "sha256": sha256_file(out),
            "partition_limit_bytes": 536870912,
            "fits": out.stat().st_size <= 536870912,
            "headroom_bytes": 536870912 - out.stat().st_size,
        }
    if args.manifest:
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                                 encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in
                      ("schema", "base", "release_version", "release_archive_sha256",
                       "seed_archive_sha256", "squashfs") if k in manifest},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
