"""Offline RC assembly and runtime rollback. No service, USB or block device access."""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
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
            if member.issym() or member.islnk():
                target = member.linkname
                require(target and not target.startswith("/"), "unsafe archive link: " + name)
                base = Path(name).parent
                resolved = os.path.normpath(str(base / target))
                require(resolved != ".." and not resolved.startswith("../"),
                        "unsafe archive link: " + name)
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
    require(path.is_file() and base.resolve() in path.resolve().parents and
            path.stat().st_size > 0, "missing or external file: " + name)
    return path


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
            hashes = {p: lc.sha256_file(file_in(rt, p)) for p in TRACKED}
            require(not os.path.lexists(rt / ".phase3.json"), "reserved metadata")
            write_json(rt / ".phase3.json", dict(version=version, pins=expected, files=hashes))
            os.rename(rt, dest)
            sync_dir(dest.parent)
        return dest


def verify_path(path, name):
    check_name(name)
    require(path.is_dir() and not path.is_symlink(), "unknown release")
    manifest = json.loads(file_in(path, ".phase3.json").read_text())
    required = set(TRACKED)
    for p in EXEC:
        require(os.access(file_in(path, p), os.X_OK), "not executable: " + p)
    require(manifest["version"] == name and set(manifest["files"]) == required, "invalid manifest")
    for p, digest in manifest["files"].items():
        require(lc.sha256_file(file_in(path, p)) == digest, "changed file: " + p)
    return path


def verify(root, name):
    return verify_path(root / "releases" / name, name)


def link_value(root, key):
    link = root / key
    if not os.path.lexists(link):
        return None
    target = os.readlink(link)
    name = Path(target).name
    require(target == "releases/" + name, "unexpected link")
    verify(root, name)
    return name


def point(root, key, name):
    if name is None:
        try:
            (root / key).unlink()
        except FileNotFoundError:
            pass
    else:
        verify(root, name)
        lc.atomic_symlink("releases/" + name, root / key)
    sync_dir(root)


def restore(root, journal):
    require(journal.is_file() and not journal.is_symlink(), "invalid journal")
    old = json.loads(journal.read_text())
    for key in ("current", "previous"):
        if old[key] is not None:
            verify(root, old[key])
    for key in ("current", "previous"):
        point(root, key, old[key])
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
        old = {key: link_value(root, key) for key in ("current", "previous")}
        require(version != old["current"], "already active")
        path = verify(root, version)
        write_json(journal, old)
        try:
            point(root, "previous", old["current"])
            point(root, "current", version)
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


def activate_release(root, version, allow_device=False):
    """Point current at a verified release and leave a health-trial marker."""
    with locked(root, allow_device) as root:
        require(not os.path.lexists(root / ".phase3-pending"), "run recovery first")
        require(not os.path.lexists(root / ".phase3-trial"), "pending trial; commit or roll back")
        require(isinstance(version, str), "invalid release name")
        check_name(version)
        old = {key: link_value(root, key) for key in ("current", "previous")}
        require(version != old["current"], "already active")
        verify(root, version)
        write_json(root / ".phase3-pending", old)
        point(root, "previous", old["current"])
        point(root, "current", version)
        write_json(root / ".phase3-trial", {
            "current": version,
            "old_current": old["current"],
            "old_previous": old["previous"],
            "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "started_uptime": uptime_seconds(),
            "healthy_samples": 0,
        })
        (root / ".phase3-pending").unlink()
        sync_dir(root)
        return version


def commit_trial(root, allow_device=False):
    with locked(root, allow_device) as root:
        trial = root / ".phase3-trial"
        require(trial.is_file() and not trial.is_symlink(), "no pending trial")
        data = json.loads(trial.read_text())
        require(link_value(root, "current") == data.get("current"),
                "active release changed since trial")
        trial.unlink()
        sync_dir(root)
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


def _rollback_trial_locked(root):
    trial = root / ".phase3-trial"
    require(trial.is_file() and not trial.is_symlink(), "no pending trial")
    data = json.loads(trial.read_text())
    require(raw_link_value(root, "current") == data.get("current"),
            "active release changed since trial")
    write_json(root / ".phase3-pending", {
        "current": data.get("old_current"),
        "previous": data.get("old_previous"),
    })
    restore(root, root / ".phase3-pending")
    trial.unlink()
    sync_dir(root)
    return data.get("old_current")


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
        else:
            # The active release is damaged; restore the known-good previous
            # pointer and leave no previous pointer to broken code.
            write_json(root / ".phase3-pending", {"current": previous, "previous": None})
            write_json(root / ".phase3-rollback-broken", {"release": current})
        point(root, "current", previous)
        point(root, "previous", current if current_valid else None)
        (root / ".phase3-pending").unlink()
        sync_dir(root)
        return previous


def status(root, allow_device=False):
    with locked(root, allow_device) as root:
        trial = root / ".phase3-trial"
        return {
            "root": str(root),
            "current": link_value(root, "current"),
            "previous": link_value(root, "previous"),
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
