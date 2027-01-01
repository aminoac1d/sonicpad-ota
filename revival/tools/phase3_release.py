"""Offline RC assembly and runtime rollback. No service, USB or block device access."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import stat
import tarfile
import tempfile
import time

import c3_lifecycle as lc

REPO = Path(__file__).resolve().parents[1]
RUNTIME = ("python/bin/python3.12", "klipper/klippy/klippy.py",
           "moonraker/moonraker/moonraker.py", "dict/klipper.dict",
           "lib/libsodium.so.18", "site/guard/sitecustomize.py")
PATCHED_RUNTIME = (
    "moonraker/moonraker/components/application.py",
    "moonraker/moonraker/components/file_manager/file_manager.py",
)
VERSION_FILES = {
    "klipper/klippy/.version": "v0.14.0+c9559fa",
    "moonraker/moonraker/.version": "v0.11.0+985c1d0",
}
# Creality config migration: remove stale vendor update client, keep timelapse.
COMPAT_FILES = {
    "moonraker/moonraker/components/timelapse.py":
        "compat/moonraker/components/timelapse.py",
}
CORS_OLD = '            "X-Api-Key"\n'
CORS_NEW = '            "X-Api-Key, CXSW-OS-LANG, CXSW_OS_LANG"\n'
FM_DATA_OLD = '''    def register_data_folder(
        self, folder_name: str, full_access: bool = False
    ) -> pathlib.Path:
        new_path = self.datapath.joinpath(folder_name)
        if not new_path.exists():
            try:
                new_path.mkdir()
            except Exception:
                pass
        self.register_directory(folder_name, str(new_path), full_access)
        return new_path
'''
FM_DATA_NEW = '''    def _sonicpad_path(self, root: str):
        slot = None
        try:
            app_args = self.server.get_app_args()
            parent = pathlib.Path(app_args.get("config_file", "")).parent.name
            if parent == "printer_config":
                slot = 1
            elif parent.startswith("printer_config"):
                tail = parent[len("printer_config"):]
                if tail.isdigit() and 1 <= int(tail) <= 4:
                    slot = int(tail)
            if slot is None:
                data_name = pathlib.Path(app_args.get("data_path", "")).name
                if data_name.startswith("slot") and data_name[4:].isdigit():
                    slot = int(data_name[4:])
        except Exception:
            slot = None
        if slot is None:
            uds = self.server.config.get("klippy_uds_address", "/tmp/klippy_uds")
            mapping = {
                "/tmp/klippy_uds": 1,
                "/tmp/klippy_uds2": 2,
                "/tmp/klippy_uds3": 3,
                "/tmp/klippy_uds4": 4,
            }
            slot = mapping.get(uds, 1)
        suffix = "" if slot == 1 else str(slot)
        cfg_name = "printer_config" + suffix
        log_name = "printer_logs" + suffix
        fixed = {
            "config": "/mnt/UDISK/" + cfg_name,
            "logs": "/mnt/UDISK/" + log_name,
            "gcodes": "/mnt/UDISK/.crealityprint/upload",
            "timelapse": "/mnt/UDISK/.crealityprint/video",
            "timelapse_frames": "/mnt/UDISK/.crealityprint/snapshot",
            "config_examples": "/usr/share/klipper/config",
            "docs": "/usr/share/klipper/docs",
        }
        return fixed.get(root)

    def register_data_folder(
        self, folder_name: str, full_access: bool = False
    ) -> pathlib.Path:
        fixed = self._sonicpad_path(folder_name)
        new_path = pathlib.Path(fixed) if fixed else self.datapath.joinpath(folder_name)
        if not new_path.exists():
            try:
                new_path.mkdir(parents=True)
            except Exception:
                pass
        self.register_directory(folder_name, str(new_path), full_access)
        return new_path
'''
FM_DIR_OLD = '''        if path is None:
            return False
        path = os.path.abspath(os.path.expanduser(path))
'''
FM_DIR_NEW = '''        if path is None:
            return False
        sonic_fixed = self._sonicpad_path(root)
        if sonic_fixed:
            path = sonic_fixed
        path = os.path.abspath(os.path.expanduser(path))
'''
BUILDER = ("core.py", "service.py", "routing_proxy.py", "eligibility.py",
           "elfcheck.py", "profiles.py", "constants.py", "source.json",
           "__init__.py", "bin/elf2uf2-aarch64", "bin/g++", "bin/elf2uf2-aarch64.sha256")
SOURCE = "sources/klipper-v0.14.0.tar.gz"


CPP = '#!/bin/sh\nexec /usr/share/gcc-arm-none-eabi/bin/arm-none-eabi-cpp "$@"\n'
EXEC = (RUNTIME[0], "builder/bin/cpp", "builder/bin/g++", "builder/bin/elf2uf2-aarch64")


def location(name):
    return ("builder/" if name.startswith("bin/") else "builder/mcu_builder/") + name


TRACKED = (RUNTIME + PATCHED_RUNTIME + tuple(VERSION_FILES) +
           tuple(COMPAT_FILES) +
           tuple(map(location, BUILDER + (SOURCE,))) + ("builder/bin/cpp",))

# Exact tracked-file set of the already shipped RC1/RC2 release archives.
# Kept frozen so later RC3 tracking changes cannot invalidate old releases
# that must remain installable/rollback targets.
LEGACY_TRACKED = (
    "builder/bin/cpp",
    "builder/bin/elf2uf2-aarch64",
    "builder/bin/elf2uf2-aarch64.sha256",
    "builder/bin/g++",
    "builder/mcu_builder/__init__.py",
    "builder/mcu_builder/constants.py",
    "builder/mcu_builder/core.py",
    "builder/mcu_builder/elfcheck.py",
    "builder/mcu_builder/eligibility.py",
    "builder/mcu_builder/profiles.py",
    "builder/mcu_builder/routing_proxy.py",
    "builder/mcu_builder/service.py",
    "builder/mcu_builder/source.json",
    "builder/mcu_builder/sources/klipper-v0.14.0.tar.gz",
    "dict/klipper.dict",
    "klipper/klippy/.version",
    "klipper/klippy/klippy.py",
    "lib/libsodium.so.18",
    "moonraker/moonraker/.version",
    "moonraker/moonraker/components/application.py",
    "moonraker/moonraker/components/file_manager/file_manager.py",
    "moonraker/moonraker/components/timelapse.py",
    "moonraker/moonraker/moonraker.py",
    "python/bin/python3.12",
    "site/guard/sitecustomize.py",
)

# RC3 release manifests cover the complete release tree. RC1/RC2 archives
# predate that format and only carry the tracked subset; they remain accepted
# for rollback but cannot be silently downgraded for any other version name.
FULL_MANIFEST_SCHEMA = "sonicpad-phase3e-full/1"
RESERVED_MANIFEST = ".phase3.json"
REJECTED_MARKER = ".phase3-activation-rejected"
LEGACY_VERSION = re.compile(r"rc[12](?:-[A-Za-z0-9._-]+)?\Z")
HEX_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def safe_extract(archive, dest):
    """Extract a trusted local archive without path/link escapes.

    Implemented explicitly rather than with tarfile.data_filter so the device
    release manager remains usable with the stock Python 3.7 interpreter.
    """
    dest = Path(dest)
    with tarfile.open(archive, "r:gz") as tf:
        for member in tf.getmembers():
            name = member.name
            require(name and not name.startswith("/") and ".." not in Path(name).parts,
                    "unsafe archive path: " + name)
            require(member.isfile() or member.isdir() or member.issym() or member.islnk(),
                    "unsupported archive member: " + name)
            if member.issym():
                target = member.linkname
                require(target and not target.startswith("/"), "unsafe archive link: " + name)
                base = Path(name).parent
                resolved = os.path.normpath(str(base / target))
                require(resolved != ".." and not resolved.startswith("../"),
                        "unsafe archive link: " + name)
            elif member.islnk():
                # Hard-link names are relative to the archive root, unlike
                # symlink targets which are relative to the member's parent.
                target = member.linkname
                require(target and not target.startswith("/"), "unsafe archive link: " + name)
                resolved = posixpath.normpath(target)
                require(resolved not in ("", ".", "..") and
                        not resolved.startswith("../"), "unsafe archive link: " + name)
                require(".." not in target.split("/"), "unsafe archive link: " + name)
        tf.extractall(dest)


def patch_moonraker_cors(path):
    text = path.read_text(encoding="utf-8")
    require(text.count(CORS_OLD) == 1, "unexpected Moonraker CORS header block")
    path.write_text(text.replace(CORS_OLD, CORS_NEW), encoding="utf-8")


def patch_moonraker_file_manager(path):
    """Restore Creality's fixed config/gcode/log paths without changing user data."""
    text = path.read_text(encoding="utf-8")
    require(text.count(FM_DATA_OLD) == 1, "unexpected Moonraker data-folder block")
    text = text.replace(FM_DATA_OLD, FM_DATA_NEW)
    require(text.count(FM_DIR_OLD) == 1, "unexpected Moonraker directory block")
    text = text.replace(FM_DIR_OLD, FM_DIR_NEW)
    require("register_directory" in text and "def _sonicpad_path" in text,
            "Moonraker file manager patch incomplete")
    path.write_text(text, encoding="utf-8")


def write_version_metadata(rt):
    for name, value in VERSION_FILES.items():
        path = rt / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value + "\n", encoding="utf-8")


def pins(repo=REPO):
    fit = json.loads((repo / "artifacts/phase2c/combined-rootfs/fit.json").read_text())
    actual = json.loads((repo / "artifacts/phase2d/physical-build.json").read_text())
    src = json.loads((repo / "mcu_builder/source.json").read_text())
    require(src["commit"] == actual["source"]["commit"] and
            src["release"] == actual["source"]["version"] and
            src["archive"] == SOURCE and
            src["archive_sha256"] == actual["source"]["archive_sha256"] ==
            fit["builder_source_archive"]["sha256"], "host/builder evidence mismatch")
    require(fit["combined_sqsh_bytes"] <= fit["partition_limit_bytes"], "oversize baseline")
    native = json.loads((repo / "tools/phase2d_native_builder/pins.json").read_text())
    require(native["source"] == dict(archive_sha256=src["archive_sha256"],
            commit=src["commit"], release=src["release"]) and
            native["runtime_archive"] == fit["runtime_archive"], "native pin mismatch")
    files = {f["source_path"]: f["sha256"] for f in native["files"]}
    return dict(commit=src["commit"], source_sha256=src["archive_sha256"],
                builder={p: files["mcu_builder/" + p] for p in BUILDER},
                python=native["runtime_python"]["sha256"],
                runtime_sha256=fit["runtime_archive"]["sha256"])


def check_name(name):
    require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}", name),
            "invalid release name")


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(data, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)
    sync_dir(path.parent)


@contextlib.contextmanager
def locked(root, allow_device=False):
    root = Path(root)
    require(not root.is_symlink(), "linked root")
    root = root.resolve()
    if allow_device:
        require(str(root) == "/mnt/UDISK/sonicpad" or
                str(root).startswith("/mnt/UDISK/sonicpad/"),
                "unexpected device release root")
    else:
        require(root != Path("/") and not str(root).startswith(("/mnt/UDISK", "/dev/")),
                "offline only")
    root.mkdir(exist_ok=True, parents=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        releases = root / "releases"
        require(not releases.is_symlink(), "linked releases")
        releases.mkdir(exist_ok=True)
        yield root
    finally:
        os.close(fd)


def file_in(base, name):
    path = base / name
    require(path.is_file() and not path.is_symlink() and
            base.resolve() in path.resolve().parents and
            path.stat().st_size > 0, "missing or external file: " + name)
    return path


def _manifest_path(value, kind):
    require(isinstance(value, str) and value and "\x00" not in value and
            not value.startswith("/"), "invalid %s path" % kind)
    require(posixpath.normpath(value) == value and
            all(part not in ("", ".", "..") for part in value.split("/")),
            "invalid %s path" % kind)
    return value


def _symlink_target(name, target):
    require(isinstance(target, str) and target and "\x00" not in target and
            not target.startswith("/"), "unsafe symlink: " + name)
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), target))
    require(resolved not in ("", ".", "..") and not resolved.startswith("../"),
            "unsafe symlink: " + name)
    return resolved


def _scan_tree(root):
    """Return every entry under root without following symlinks."""
    root = Path(root)
    files, symlinks, directories = {}, {}, []

    def visit(prefix):
        base = root / prefix if prefix else root
        try:
            with os.scandir(str(base)) as scan:
                entries = list(scan)
        except OSError:
            raise ValueError("unreadable release directory: %s" % (prefix or "."))
        for entry in entries:
            name = entry.name if not prefix else prefix + "/" + entry.name
            if not prefix and name == RESERVED_MANIFEST:
                continue
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                raise ValueError("unreadable release entry: " + name)
            if stat.S_ISLNK(info.st_mode):
                target = os.readlink(entry.path)
                _symlink_target(name, target)
                symlinks[name] = target
            elif stat.S_ISDIR(info.st_mode):
                directories.append(name)
                visit(name)
            elif stat.S_ISREG(info.st_mode):
                files[name] = {"bytes": info.st_size,
                               "sha256": lc.sha256_file(entry.path)}
            else:
                raise ValueError("unsupported release entry: " + name)

    visit("")
    return files, symlinks, sorted(directories)


def _tree_digest(files, symlinks, directories):
    payload = {
        "files": files,
        "symlinks": {p: (v["target"] if isinstance(v, dict) else v)
                     for p, v in symlinks.items()},
        "directories": list(directories),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def make_manifest(version, expected, tree):
    """Hash every entry in a staged release tree (excluding the manifest)."""
    files, symlinks, directories = _scan_tree(tree)
    missing = [p for p in TRACKED if p not in files]
    require(not missing, "missing tracked file: " + (missing[0] if missing else ""))
    tracked = {p: files[p]["sha256"] for p in TRACKED}
    full_files = {p: entry["sha256"] for p, entry in files.items()}
    manifest_symlinks = {
        p: {"target": target,
            "sha256": hashlib.sha256(target.encode("utf-8")).hexdigest()}
        for p, target in symlinks.items()
    }
    return {
        "schema": FULL_MANIFEST_SCHEMA,
        "version": version,
        "pins": expected,
        "files": tracked,
        "full_files": full_files,
        "symlinks": manifest_symlinks,
        "directories": directories,
        "full_tree": {
            "regular_files": len(full_files),
            "symlinks": len(manifest_symlinks),
            "directories": len(directories),
            "total_bytes": sum(entry["bytes"] for entry in files.values()),
            "sha256": _tree_digest(full_files, manifest_symlinks, directories),
        },
    }


def stage(root, version, runtime, builder, expected):
    """Assemble from a trusted checkout and seed in a private Linux workspace."""
    check_name(version)
    builder = Path(builder)
    with locked(root) as root:
        dest = root / "releases" / version
        require(not os.path.lexists(dest), "release already exists")
        with tempfile.TemporaryDirectory(dir=root / "releases", prefix=".stage-") as temp:
            work = Path(temp)
            archive = work / "runtime.tar.gz"
            shutil.copyfile(runtime, archive)
            require(lc.sha256_file(archive) == expected["runtime_sha256"], "wrong runtime")
            required = lc.archive_info(archive)[0] + (builder / SOURCE).stat().st_size
            require(shutil.disk_usage(work).free >= required + 64 * 1024**2, "insufficient space")
            payload = work / "payload"
            payload.mkdir()
            safe_extract(archive, payload)
            rt = payload / "sonicpad-runtime"
            require(list(payload.iterdir()) == [rt] and rt.is_dir() and not rt.is_symlink(),
                    "unexpected seed layout")
            for name in RUNTIME + PATCHED_RUNTIME:
                file_in(rt, name)
            require(os.access(rt / RUNTIME[0], os.X_OK), "Python is not executable")
            require(lc.sha256_file(rt / RUNTIME[0]) == expected["python"], "wrong Python")
            write_version_metadata(rt)
            patch_moonraker_cors(rt / PATCHED_RUNTIME[0])
            patch_moonraker_file_manager(rt / PATCHED_RUNTIME[1])
            if version == "rc10":
                import phase3q_runtime_patch
                phase3q_runtime_patch.patch_file_manager(
                    rt / PATCHED_RUNTIME[1])
                phase3q_runtime_patch.patch_klippy_apis(
                    rt / "moonraker/moonraker/components/klippy_apis.py")
            for target, source in COMPAT_FILES.items():
                out = rt / target
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(file_in(REPO, source), out)
            target = rt / "builder"
            target.mkdir()
            for name in BUILDER + (SOURCE,):
                out = rt / location(name)
                out.parent.mkdir(exist_ok=True)
                shutil.copy2(file_in(builder, name), out)
            for name in BUILDER:
                require(lc.sha256_file(rt / location(name)) == expected["builder"][name],
                        "builder pin mismatch: " + name)
            (target / "bin/cpp").write_text(CPP)
            for name in EXEC[1:]:
                (rt / name).chmod(0o755)
            target = target / "mcu_builder"
            src = json.loads((target / "source.json").read_text())
            require(src["commit"] == expected["commit"] and src["archive"] == SOURCE and
                    src["archive_sha256"] == expected["source_sha256"] ==
                    lc.sha256_file(target / SOURCE), "wrong MCU source")
            with tarfile.open(target / SOURCE, "r:gz") as tf:
                paths = {m.name.split("/", 1)[-1] for m in tf if m.isfile()}
                require({"Makefile", "klippy/klippy.py"} <= paths
                        and any(p.startswith("lib/kconfiglib/") for p in paths)
                        and any(p.startswith("lib/stm32f4/") for p in paths),
                        "incomplete MCU build source")
            require(not os.path.lexists(rt / RESERVED_MANIFEST), "reserved metadata")
            for name in EXEC:
                require(os.access(file_in(rt, name), os.X_OK),
                        "not executable: " + name)
            write_json(rt / RESERVED_MANIFEST, make_manifest(version, expected, rt))
            os.rename(rt, dest)
            sync_dir(dest.parent)
        return dest


def _verify_legacy(path, manifest, name):
    required = set(LEGACY_TRACKED)
    require(isinstance(manifest.get("files"), dict) and
            set(manifest["files"]) == required, "invalid manifest")
    for p in EXEC:
        require(os.access(file_in(path, p), os.X_OK), "not executable: " + p)
    for p, digest in manifest["files"].items():
        require(lc.sha256_file(file_in(path, p)) == digest, "changed file: " + p)


def _verify_full(path, manifest, name):
    require(manifest.get("schema") == FULL_MANIFEST_SCHEMA,
            "unsupported manifest schema")
    full_files = manifest.get("full_files")
    symlinks = manifest.get("symlinks")
    directories = manifest.get("directories")
    summary = manifest.get("full_tree")
    tracked_hashes = manifest.get("files")
    require(isinstance(tracked_hashes, dict) and
            set(tracked_hashes) == set(TRACKED), "invalid manifest")
    require(isinstance(full_files, dict) and isinstance(symlinks, dict) and
            isinstance(directories, list) and isinstance(summary, dict),
            "invalid full manifest")
    for p in TRACKED:
        require(full_files.get(p) == tracked_hashes[p], "invalid manifest")
    for p, digest in full_files.items():
        _manifest_path(p, "file")
        require(isinstance(digest, str) and HEX_DIGEST.fullmatch(digest),
                "invalid file digest: " + str(p))
    for p, entry in symlinks.items():
        _manifest_path(p, "symlink")
        require(isinstance(entry, dict) and set(entry) == {"target", "sha256"},
                "invalid symlink entry: " + str(p))
        target = entry.get("target")
        _symlink_target(p, target)
        require(isinstance(entry.get("sha256"), str) and
                entry["sha256"] ==
                hashlib.sha256(target.encode("utf-8")).hexdigest(),
                "invalid symlink digest: " + p)
    file_set, symlink_set, dir_set = set(full_files), set(symlinks), set()
    require(len(directories) == len(set(directories)), "duplicate directory entry")
    for d in directories:
        _manifest_path(d, "directory")
        dir_set.add(d)
    require(not (file_set & symlink_set) and not (file_set & dir_set) and
            not (symlink_set & dir_set), "overlapping manifest entries")
    require(RESERVED_MANIFEST not in file_set and
            RESERVED_MANIFEST not in symlink_set and
            RESERVED_MANIFEST not in dir_set, "invalid manifest entry")
    for p in list(file_set | symlink_set):
        parent = posixpath.dirname(p)
        while parent:
            require(parent in dir_set, "manifest missing directory: " + parent)
            parent = posixpath.dirname(parent)
    require(summary.get("regular_files") == len(full_files) and
            summary.get("symlinks") == len(symlinks) and
            summary.get("directories") == len(directories),
            "invalid manifest counts")
    require(summary.get("sha256") ==
            _tree_digest(full_files, symlinks, directories),
            "manifest digest mismatch")
    actual_files, actual_symlinks, actual_directories = _scan_tree(path)
    for d in sorted(set(actual_directories) - dir_set):
        raise ValueError("unexpected directory: " + d)
    for d in sorted(dir_set - set(actual_directories)):
        raise ValueError("missing directory: " + d)
    for p in sorted(file_set & set(actual_symlinks)):
        raise ValueError("changed file: " + p)
    for p in sorted(symlink_set & set(actual_files)):
        raise ValueError("changed symlink: " + p)
    for p in sorted(set(actual_files) - file_set):
        raise ValueError("unexpected file: " + p)
    for p in sorted(set(actual_symlinks) - symlink_set):
        raise ValueError("unexpected symlink: " + p)
    for p in sorted(file_set - set(actual_files)):
        raise ValueError("missing file: " + p)
    for p in sorted(symlink_set - set(actual_symlinks)):
        raise ValueError("missing symlink: " + p)
    for p in sorted(file_set & set(actual_files)):
        require(actual_files[p]["sha256"] == full_files[p], "changed file: " + p)
    for p in sorted(symlink_set & set(actual_symlinks)):
        require(actual_symlinks[p] == symlinks[p]["target"],
                "changed symlink: " + p)
    require(sum(entry["bytes"] for entry in actual_files.values()) ==
            summary.get("total_bytes"), "release size mismatch")
    for p in EXEC:
        require(p in actual_files and os.access(path / p, os.X_OK),
                "not executable: " + p)


def verify_path(path, name):
    check_name(name)
    require(path.is_dir() and not path.is_symlink(), "unknown release")
    manifest = json.loads(file_in(path, RESERVED_MANIFEST).read_text())
    require(isinstance(manifest, dict) and manifest.get("version") == name,
            "invalid manifest")
    full_format = any(k in manifest for k in
                      ("schema", "full_files", "symlinks", "directories", "full_tree"))
    if full_format:
        _verify_full(path, manifest, name)
    else:
        # Preserve existing RC1/RC2 archives for rollback, but do not accept a
        # downgraded manifest for a newer release.
        require(isinstance(name, str) and LEGACY_VERSION.fullmatch(name),
                "legacy manifest not accepted for " + str(name))
        _verify_legacy(path, manifest, name)
    return path


def manifest_sha256(path):
    return lc.sha256_file(file_in(path, RESERVED_MANIFEST))


def verify(root, name):
    return verify_path(root / "releases" / name, name)


def link_value(root, key, check=True):
    link = root / key
    if not os.path.lexists(link):
        return None
    target = os.readlink(link)
    name = Path(target).name
    require(target == "releases/" + name, "unexpected link")
    if check:
        verify(root, name)
    return name


def point(root, key, name, checked=False):
    if name is None:
        try:
            (root / key).unlink()
        except FileNotFoundError:
            pass
    else:
        if not checked:
            verify(root, name)
        lc.atomic_symlink("releases/" + name, root / key)
    sync_dir(root)


def restore(root, journal):
    require(journal.is_file() and not journal.is_symlink(), "invalid journal")
    old = json.loads(journal.read_text())
    require(isinstance(old, dict), "invalid journal")
    require("current" in old and "previous" in old, "invalid journal")
    checked = set()
    for key in ("current", "previous"):
        name = old.get(key)
        require(name is None or isinstance(name, str), "invalid journal")
        if name is not None and name not in checked:
            verify(root, name)
            checked.add(name)
    for key in ("current", "previous"):
        point(root, key, old.get(key), checked=True)
    journal.unlink()
    sync_dir(root)


def recover(root, allow_device=False):
    with locked(root, allow_device) as root:
        journal = root / ".phase3-pending"
        if not os.path.lexists(journal):
            return False
        restore(root, journal)
        trial = root / ".phase3-trial"
        if trial.is_file() and not trial.is_symlink():
            trial.unlink()
            sync_dir(root)
        return True


def trial(root, version, probe):
    """Offline only. Caller must test the specific candidate, never the stock port."""
    with locked(root) as root:
        journal = root / ".phase3-pending"
        require(not os.path.lexists(journal), "run recovery first")
        old = {key: raw_link_value(root, key) for key in ("current", "previous")}
        checked = set()
        for name in old.values():
            if name is not None and name not in checked:
                verify(root, name)
                checked.add(name)
        require(version != old["current"], "already active")
        path = verify(root, version)
        write_json(journal, old)
        try:
            point(root, "previous", old["current"], checked=True)
            point(root, "current", version, checked=True)
            require(probe(path) is True, "candidate health failed")
            require(link_value(root, "current") == version, "candidate changed")
        except BaseException:
            restore(root, journal)
            raise
        journal.unlink()
        sync_dir(root)


def install_archive(root, archive, expected_sha256=None, version=None,
                    allow_device=False):
    """Install a versioned release archive without touching current/previous."""
    archive = Path(archive)
    with locked(root, allow_device) as root:
        if expected_sha256 is not None:
            require(lc.sha256_file(archive) == expected_sha256,
                    "release archive checksum mismatch")
        required = lc.archive_info(archive)[0] + 32 * 1024**2
        require(shutil.disk_usage(root / "releases").free >= required,
                "insufficient space for release archive")
        with tempfile.TemporaryDirectory(dir=root / "releases", prefix=".install-") as temp:
            work = Path(temp)
            safe_extract(archive, work)
            entries = list(work.iterdir())
            require(len(entries) == 1 and entries[0].is_dir() and
                    not entries[0].is_symlink(), "release archive must have one root")
            src = entries[0]
            name = src.name
            if version is not None:
                require(name == version, "release archive version mismatch")
            verify_path(src, name)
            dest = root / "releases" / name
            require(not os.path.lexists(dest), "release already exists")
            os.rename(src, dest)
            sync_dir(dest.parent)
            return dest


def uptime_seconds():
    try:
        with open("/proc/uptime") as f:
            return float(f.read().split()[0])
    except Exception:
        return None


def boot_id():
    """Return a stable identity for the current boot.

    SONICPAD_BOOT_ID is an explicit test hook for disposable chroot labs.
    Production init scripts do not set it; they read the kernel boot_id.
    """
    override = os.environ.get("SONICPAD_BOOT_ID")
    if override:
        return override.strip()
    try:
        value = Path("/proc/sys/kernel/random/boot_id").read_text(
            encoding="utf-8").strip()
        if value:
            return value
    except Exception:
        pass
    try:
        for line in Path("/proc/stat").read_text(encoding="utf-8").splitlines():
            if line.startswith("btime "):
                return "btime-" + line.split()[1]
    except Exception:
        pass
    return "unknown-boot"


def _rootfs_release(rootfs=None):
    base = Path(rootfs if rootfs is not None else
                os.environ.get("SONICPAD_ROOTFS", "/"))
    result = {}
    try:
        text = (base / "etc/sonicpad-release").read_text(
            encoding="utf-8", errors="replace")
    except OSError:
        return result
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            if key.strip() in ("rootfs", "runtime", "base"):
                result[key.strip()] = value.strip()
    return result


def runtime_identity(root, rootfs=None):
    """Truthful installed-rootfs versus effective-runtime identity.

    The stock machine_version/OTA response is derived from the installed
    rootfs.  It cannot be used alone to prove which runtime is executing.
    """
    root = Path(root)
    installed = _rootfs_release(rootfs)
    try:
        current = raw_link_value(root, "current")
    except Exception:
        current = None
    try:
        previous = raw_link_value(root, "previous")
    except Exception:
        previous = None
    trial_doc = None
    trial_path = root / ".phase3-trial"
    if trial_path.is_file() and not trial_path.is_symlink():
        try:
            trial_doc = json.loads(trial_path.read_text(encoding="utf-8"))
        except Exception:
            trial_doc = {"corrupt": True}
    rejected = rejected_activation(root)
    installed_runtime = installed.get("runtime")
    if not installed_runtime and installed.get("rootfs"):
        name = installed["rootfs"]
        if "-" in name:
            installed_runtime = name.rsplit("-", 1)[-1]
    identity = {
        "schema": "sonicpad-runtime-identity/1",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "boot_id": boot_id(),
        "installed_rootfs": installed.get("rootfs"),
        "installed_runtime": installed_runtime,
        "installed_base": installed.get("base"),
        "effective_runtime": current,
        "previous_runtime": previous,
        "fallback": bool(installed_runtime and current and
                         installed_runtime != current),
        "trial": trial_doc,
        "rejected": rejected,
    }
    identity["mismatch"] = identity["fallback"]
    return identity


def write_runtime_identity(root, rootfs=None):
    """Atomically publish the identity document for health/UI/audit tools."""
    root = Path(root)
    try:
        state_dir = root / "state"
        if not state_dir.is_dir():
            # Preserve the pre-existing offline test/lab contract: do not
            # create the state tree merely from a pointer operation.  On a
            # booted device runtime_boot has already created it.
            return None
        doc = runtime_identity(root, rootfs=rootfs)
        path = state_dir / "runtime-identity.json"
        tmp = path.with_name(".runtime-identity.%d" % os.getpid())
        tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n",
                       encoding="utf-8")
        os.chmod(str(tmp), 0o644)
        os.replace(str(tmp), str(path))
        sync_dir(path.parent)
        return doc
    except Exception:
        return None


def activate_release(root, version, allow_device=False):
    """Point current at a verified release and leave a health-trial marker."""
    with locked(root, allow_device) as root:
        require(not os.path.lexists(root / ".phase3-pending"), "run recovery first")
        require(not os.path.lexists(root / ".phase3-trial"), "pending trial; commit or roll back")
        require(isinstance(version, str), "invalid release name")
        check_name(version)
        old = {key: raw_link_value(root, key) for key in ("current", "previous")}
        require(version != old["current"], "already active")
        checked = set()
        for name in old.values():
            if name is not None and name not in checked:
                verify(root, name)
                checked.add(name)
        path = verify(root, version)
        anchor = manifest_sha256(path)
        write_json(root / ".phase3-pending", old)
        point(root, "previous", old["current"], checked=True)
        point(root, "current", version, checked=True)
        write_json(root / ".phase3-trial", {
            "current": version,
            "old_current": old["current"],
            "old_previous": old["previous"],
            "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "started_uptime": uptime_seconds(),
            "boot_id": boot_id(),
            "healthy_samples": 0,
            # Binds commit to the exact manifest bytes verified at activation.
            "manifest_sha256": anchor,
        })
        (root / ".phase3-pending").unlink()
        rejected = root / REJECTED_MARKER
        if rejected.is_file() and not rejected.is_symlink():
            rejected.unlink()
        sync_dir(root)
        # Publish the new generation immediately.  Long-running services are
        # gated on release+boot_id, so a live activate/rollback cannot strand
        # them waiting for a later health sample.  During a cold boot
        # runtime_boot.sh removes the marker before this point and publishes it
        # after activation; sync_runtime_ready is a no-op in that case.
        if (root / "state/runtime-ready").is_file():
            sync_runtime_ready(root)
        write_runtime_identity(root)
        return version


def commit_trial(root, allow_device=False):
    with locked(root, allow_device) as root:
        trial = root / ".phase3-trial"
        require(trial.is_file() and not trial.is_symlink(), "no pending trial")
        data = json.loads(trial.read_text())
        current = raw_link_value(root, "current")
        require(current is not None and current == data.get("current"),
                "active release changed since trial")
        path = verify(root, current)
        expected = data.get("manifest_sha256")
        if expected is not None:
            require(manifest_sha256(path) == expected,
                    "release manifest changed since trial")
        trial.unlink()
        rejected = root / REJECTED_MARKER
        if rejected.is_file() and not rejected.is_symlink() and \
                (rejected_activation(root) or {}).get("release") == current:
            rejected.unlink()
        # An explicit `activate` trial is committed while services keep
        # running; keep the diagnostic boot marker truthful without waiting
        # for the next reboot.
        sync_runtime_ready(root)
        sync_dir(root)
        write_runtime_identity(root)
        return True


def raw_link_value(root, key):
    """Read a release pointer without verifying the target release.

    Needed when rolling back from a damaged candidate; restore() still
    verifies the known-good target before pointing at it.
    """
    link = root / key
    if not os.path.lexists(link):
        return None
    require(link.is_symlink(), "unexpected link")
    target = os.readlink(link)
    name = Path(target).name
    require(target == "releases/" + name, "unexpected link")
    check_name(name)
    return name


def rejected_activation(root):
    """Return the last failed boot-activation record, if any."""
    path = Path(root) / REJECTED_MARKER
    if not path.is_file() or path.is_symlink():
        return None
    try:
        data = json.loads(path.read_text())
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _mark_rejected(root, release, manifest_sha, fallback, reason):
    """Persist a failed trial so boot activation cannot loop on every boot."""
    if release is None:
        return
    write_json(Path(root) / REJECTED_MARKER, {
        "schema": "sonicpad-runtime-activation-rejected/1",
        "release": release,
        "manifest_sha256": manifest_sha,
        "fallback": fallback,
        "reason": reason,
        "rejected_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    })


def _rollback_trial_locked(root):
    trial = root / ".phase3-trial"
    require(trial.is_file() and not trial.is_symlink(), "no pending trial")
    data = json.loads(trial.read_text())
    require(raw_link_value(root, "current") == data.get("current"),
            "active release changed since trial")
    failed_release = data.get("current")
    failed_manifest = data.get("manifest_sha256")
    fallback = data.get("old_current")
    write_json(root / ".phase3-pending", {
        "current": data.get("old_current"),
        "previous": data.get("old_previous"),
    })
    restore(root, root / ".phase3-pending")
    trial.unlink()
    sync_dir(root)
    sync_runtime_ready(root)
    _mark_rejected(root, failed_release, failed_manifest, fallback,
                   data.get("last_error") or "runtime trial rolled back")
    write_runtime_identity(root)
    return data.get("old_current")


def sync_runtime_ready(root):
    """Refresh the diagnostic runtime-ready release after a pointer rollback.

    runtime_boot.sh writes this marker at boot.  When health or an explicit
    rollback switches current without rebooting, keep the marker content
    truthful instead of leaving the failed release name until the next boot.
    The seed_version line and time field are rewritten atomically; the marker
    remains a diagnostic file, not the pointer of record.
    """
    root = Path(root)
    marker = root / "state/runtime-ready"
    if not marker.is_file() or marker.is_symlink():
        return False
    try:
        current = raw_link_value(root, "current")
        if not current:
            return False
        body = "release=releases/%s\nseed_version=%s\nboot_id=%s\ntime=%s\n" % (
            current, _seed_from_marker(marker), boot_id(),
            time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        tmp = marker.parent / (".runtime-ready.%d" % os.getpid())
        tmp.write_text(body, encoding="utf-8")
        os.chmod(str(tmp), 0o644)
        os.replace(str(tmp), str(marker))
        sync_dir(marker.parent)
        write_runtime_identity(root)
        return True
    except Exception:
        return False


def _seed_from_marker(marker):
    try:
        for line in Path(marker).read_text(encoding="utf-8").splitlines():
            if line.startswith("seed_version="):
                return line.split("=", 1)[1]
    except Exception:
        pass
    return ""


def rollback_trial(root, allow_device=False):
    with locked(root, allow_device) as root:
        return _rollback_trial_locked(root)


def rollback(root, allow_device=False):
    """Explicit swap of current and previous (or restore a pending trial)."""
    with locked(root, allow_device) as root:
        if os.path.lexists(root / ".phase3-trial"):
            return _rollback_trial_locked(root)
        require(not os.path.lexists(root / ".phase3-pending"), "run recovery first")
        current = raw_link_value(root, "current")
        previous = raw_link_value(root, "previous")
        require(previous is not None, "no previous release")
        require(current is not None and current != previous, "nothing to roll back")
        verify(root, previous)
        try:
            verify(root, current)
            current_valid = True
        except Exception:
            current_valid = False
        if current_valid:
            write_json(root / ".phase3-pending", {"current": current, "previous": previous})
            failed_manifest = manifest_sha256(root / "releases" / current)
        else:
            # The active release is damaged; restore the known-good previous
            # pointer and leave no previous pointer to broken code.
            write_json(root / ".phase3-pending", {"current": previous, "previous": None})
            write_json(root / ".phase3-rollback-broken", {"release": current})
            failed_manifest = None
        point(root, "current", previous, checked=True)
        point(root, "previous", current if current_valid else None,
              checked=current_valid)
        (root / ".phase3-pending").unlink()
        sync_dir(root)
        sync_runtime_ready(root)
        _mark_rejected(root, current, failed_manifest, previous,
                       "explicit rollback to previous release")
        return previous


def status(root, allow_device=False, verify_targets=True):
    with locked(root, allow_device) as root:
        trial = root / ".phase3-trial"
        return {
            "root": str(root),
            "current": link_value(root, "current", check=verify_targets),
            "previous": link_value(root, "previous", check=verify_targets),
            "pending": os.path.lexists(root / ".phase3-pending"),
            "trial": json.loads(trial.read_text()) if trial.is_file() else None,
        }


def pack_release(root, version, out_archive):
    out_archive = Path(out_archive)
    with locked(root) as root:
        path = verify(root, version)
        with tarfile.open(out_archive, "w:gz") as tf:
            tf.add(path, arcname=version)
        return {"path": str(out_archive), "bytes": out_archive.stat().st_size,
                "sha256": lc.sha256_file(out_archive)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", type=Path, help="private disposable staging root on workstation")
    ap.add_argument("--runtime", type=Path, help="Phase C3 runtime.tar.gz")
    ap.add_argument("--recover", type=Path, help="restore interrupted offline trial pointers")
    args = ap.parse_args()
    if args.recover:
        if args.stage or args.runtime or not args.recover.is_dir():
            ap.error("use --recover alone on an existing private lab root")
        print(json.dumps({"restored": recover(args.recover)}))
        raise SystemExit(0)
    if bool(args.stage) != bool(args.runtime):
        ap.error("supply --stage and --runtime together")
    expected = pins()
    print(json.dumps(expected, indent=2))
    if args.stage:
        stage(args.stage, "rc1-lab", args.runtime, REPO / "mcu_builder", expected)
        with locked(args.stage) as lab:
            print(verify(lab, "rc1-lab"))
