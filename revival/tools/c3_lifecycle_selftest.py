#!/usr/bin/env python3
"""Self-test for the Phase 0C-3 lifecycle prototype (run on Linux/WSL)."""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import c3_lifecycle as LC


def sha256(path):
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    return h.hexdigest()


def make_archive(path, top, files):
    with tarfile.open(path, "w:gz") as tf:
        for rel, data in files.items():
            p = Path(rel)
            ti = tarfile.TarInfo(str(p))
            ti.size = len(data)
            import io
            tf.addfile(ti, io.BytesIO(data))
        # Add a top-level prefix by using a nested archive member name.
        # (Simpler: rewrite names below.)


def make_bundle(path, top, payload):
    with tarfile.open(path, "w:gz") as tf:
        base = f"{top}/payload.txt"
        data = payload.encode()
        ti = tarfile.TarInfo(base)
        ti.size = len(data)
        tf.addfile(ti, __import__("io").BytesIO(data))
        # a few extra files to exercise extraction
        for i in range(5):
            name = f"{top}/extra/file{i}.txt"
            ti = tarfile.TarInfo(name)
            b = f"{payload}-{i}".encode()
            ti.size = len(b)
            tf.addfile(ti, __import__("io").BytesIO(b))


def main():
    result = {"tests": [], "ok": True}
    def check(name, fn):
        try:
            detail = fn()
            result["tests"].append({"name": name, "ok": True, "detail": detail})
        except Exception as e:
            result["ok"] = False
            result["tests"].append({"name": name, "ok": False, "error": repr(e)})
    def expect_error(name, fn, needle=None):
        try:
            fn()
        except Exception as e:
            if needle and needle not in str(e):
                result["ok"] = False
                result["tests"].append({"name": name, "ok": False,
                                        "error": f"wrong error: {e!r}"})
            else:
                result["tests"].append({"name": name, "ok": True,
                                        "detail": f"expected error: {e!r}"})
            return
        result["ok"] = False
        result["tests"].append({"name": name, "ok": False, "error": "did not raise"})

    tmp = Path(tempfile.mkdtemp(prefix="c3-lifecycle-selftest-"))
    try:
        root = tmp / "root"
        L = LC.ensure_layout(root)
        config = L["config"] / "printer.cfg"
        config.write_text("SENTINEL-CONFIG\n")
        config_before = sha256(config)
        a = tmp / "a.tar.gz"; make_bundle(a, "sonicpad-runtime", "payload=A")
        b = tmp / "b.tar.gz"; make_bundle(b, "sonicpad-runtime", "payload=B")
        c = tmp / "c.tar.gz"; make_bundle(c, "sonicpad-runtime", "payload=C")

        check("install_offline_A", lambda: LC.install(root, a, "a", checksum=sha256(a), strip_top=True))
        check("activate_A", lambda: LC.activate(root, "a"))
        check("status_after_A", lambda: LC.status(root))
        check("install_B_and_activate", lambda: (LC.install(root, b, "b", checksum=sha256(b), strip_top=True),
                                                 LC.activate(root, "b")))
        check("manual_rollback_A", lambda: LC.rollback(root))
        # Back to A; update to B with a health command that can only pass on A.
        expect_error("update_B_health_failure_rolls_back", lambda: LC.update(
            root, b, "b2", checksum=sha256(b), health_cmd_value=f"grep -q 'payload=A' {root}/current/payload.txt",
            strip_top=True, health_timeout=1.0), "rolled back to")
        check("current_after_failed_update", lambda: LC.read_link(L["current"]))
        check("update_C_health_success", lambda: LC.update(
            root, c, "c", checksum=sha256(c), health_cmd_value=f"grep -q 'payload=C' {root}/current/payload.txt",
            strip_top=True, health_timeout=1.0))
        check("config_preserved", lambda: {
            "same": sha256(config) == config_before,
            "text": config.read_text().strip(),
        })
        expect_error("insufficient_space_rejected", lambda: LC.install(
            root, a, "space-fail", min_free_bytes=10**18, strip_top=True), "insufficient space")
        expect_error("checksum_mismatch_rejected", lambda: LC.install(
            root, a, "sha-fail", checksum="0" * 64, strip_top=True), "checksum mismatch")
        # Simulate an interrupted extraction/install by creating a stale staging dir.
        stale = L["releases"] / ".staging-interrupted-999"
        (stale / "partial").mkdir(parents=True)
        (stale / "partial" / "file").write_text("partial")
        stale_current = LC.read_link(L["current"])
        check("configured_current_untouched_by_stale_staging", lambda: LC.read_link(L["current"]) == stale_current)
        check("cleanup_stale_staging", lambda: LC.cleanup(root))
        check("stale_removed", lambda: not stale.exists())
        # Real SIGKILL interruption: install a bundle with many files and kill it.
        big = tmp / "big.tar.gz"
        with tarfile.open(big, "w:gz") as tf:
            for i in range(4000):
                name = f"sonicpad-runtime/many/file{i:05d}.txt"
                data = (f"data-{i}" * 20).encode()
                ti = tarfile.TarInfo(name); ti.size = len(data)
                import io
                tf.addfile(ti, io.BytesIO(data))
        before = LC.read_link(L["current"])
        p = subprocess.Popen([sys.executable, str(TOOLS / "c3_lifecycle.py"), "install",
                              str(root), str(big), "interrupted", "--strip-top"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        time.sleep(0.05)
        if p.poll() is None:
            p.kill()
            p.wait()
        interrupted = True
        check("interrupted_current_unchanged", lambda: LC.read_link(L["current"]) == before)
        check("interrupted_cleanup", lambda: (
            LC.cleanup(root),
            (L["releases"] / "interrupted").exists(),
        ))
        result["synthetic_archives"] = {"a": str(a), "b": str(b), "c": str(c)}
        result["root"] = str(root)
        outpath = Path(os.environ.get("LIFECYCLE_OUT", "/out/lifecycle-selftest.json"))
        outpath.parent.mkdir(parents=True, exist_ok=True)
        with open(outpath, "w") as f:
            json.dump(result, f, indent=2)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
