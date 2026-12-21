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

import c3_lifecycle as lc

REPO = Path(__file__).resolve().parents[1]
RUNTIME = ("python/bin/python3.12", "klipper/klippy/klippy.py",
           "moonraker/moonraker/moonraker.py", "dict/klipper.dict",
           "lib/libsodium.so.18", "site/guard/sitecustomize.py")
BUILDER = ("core.py", "service.py", "routing_proxy.py", "eligibility.py",
           "elfcheck.py", "profiles.py", "constants.py", "source.json",
           "__init__.py", "bin/elf2uf2-aarch64", "bin/g++", "bin/elf2uf2-aarch64.sha256")
SOURCE = "sources/klipper-v0.14.0.tar.gz"


CPP = '#!/bin/sh\nexec /usr/share/gcc-arm-none-eabi/bin/arm-none-eabi-cpp "$@"\n'
EXEC = (RUNTIME[0], "builder/bin/cpp", "builder/bin/g++", "builder/bin/elf2uf2-aarch64")


def location(name):
    return ("builder/" if name.startswith("bin/") else "builder/mcu_builder/") + name


TRACKED = RUNTIME + tuple(map(location, BUILDER + (SOURCE,))) + ("builder/bin/cpp",)


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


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
def locked(root):
    root = Path(root)
    require(not root.is_symlink(), "linked root")
    root = root.resolve()
    require(root != Path("/") and not str(root).startswith(("/mnt/UDISK", "/dev/")), "offline only")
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
            require(hasattr(tarfile, "data_filter"), "safe tar extraction unavailable")
            required = lc.archive_info(archive)[0] + (builder / SOURCE).stat().st_size
            require(shutil.disk_usage(work).free >= required + 64 * 1024**2, "insufficient space")
            payload = work / "payload"
            payload.mkdir()
            with tarfile.open(archive, "r:gz") as tf:
                tf.extractall(payload, filter="data")
            rt = payload / "sonicpad-runtime"
            require(list(payload.iterdir()) == [rt] and rt.is_dir() and not rt.is_symlink(),
                    "unexpected seed layout")
            for name in RUNTIME:
                file_in(rt, name)
            require(os.access(rt / RUNTIME[0], os.X_OK), "Python is not executable")
            require(lc.sha256_file(rt / RUNTIME[0]) == expected["python"], "wrong Python")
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


def verify(root, name):
    check_name(name)
    path = root / "releases" / name
    require(path.is_dir() and not path.is_symlink(), "unknown release")
    manifest = json.loads(file_in(path, ".phase3.json").read_text())
    required = set(TRACKED)
    for p in EXEC:
        require(os.access(file_in(path, p), os.X_OK), "not executable: " + p)
    require(manifest["version"] == name and set(manifest["files"]) == required, "invalid manifest")
    for p, digest in manifest["files"].items():
        require(lc.sha256_file(file_in(path, p)) == digest, "changed file: " + p)
    return path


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
        (root / key).unlink(missing_ok=True)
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


def recover(root):
    with locked(root) as root:
        journal = root / ".phase3-pending"
        if not os.path.lexists(journal):
            return False
        restore(root, journal)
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
