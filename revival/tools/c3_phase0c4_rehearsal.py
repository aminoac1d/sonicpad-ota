#!/usr/bin/env python3
"""Host-side offline rehearsal orchestration for Phase 0C-4.

Builds the disposable arm64 test image, runs each corrected-runner scenario in
a fresh offline container with the actual C3 runtime bundle, and saves logs.
It never talks to the physical SonicPad.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REHEARSAL = ROOT / "artifacts" / "phase0c4" / "rehearsal"
RESULTS = REHEARSAL / "results"
TOOLS = ROOT / "tools"
BUNDLE = ROOT / "artifacts" / "phase0c3" / "runtime-bundle-c3.tar.gz"
FAKE_MEMINFO = REHEARSAL / "meminfo-fake.txt"
IMAGE = "sp-c4-rehearsal:latest"
SCENARIOS = ["normal", "existing-dir", "wrong-hash", "archive-layout",
             "port-collision", "failed-startup", "memory-pressure",
             "interruption", "rollback-sigkill", "duplicate", "keep-rollback",
             "update-regression", "update-abort"]
NORMAL_MEMINFO = (
    "MemTotal:        2030720 kB\n"
    "MemFree:          728144 kB\n"
    "MemAvailable:    1433368 kB\n"
    "Buffers:            10000 kB\n"
    "Cached:            200000 kB\n"
    "SwapTotal:             0 kB\n"
    "SwapFree:              0 kB\n"
)


def run(cmd, timeout=1200):
    print("+", " ".join(str(x) for x in cmd), flush=True)
    p = subprocess.run([str(x) for x in cmd], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, timeout=timeout)
    return p.returncode, p.stdout


def main():
    if not BUNDLE.is_file():
        print("missing actual C3 bundle", file=sys.stderr)
        return 2
    RESULTS.mkdir(parents=True, exist_ok=True)
    scripts_dir = REHEARSAL / "scripts"
    if scripts_dir.exists():
        shutil.rmtree(scripts_dir)
    scripts_dir.mkdir()
    for name in ("c3_physical_lib.sh", "c3_physical_preflight.sh",
                 "c3_physical_run.sh", "c3_physical_rollback.sh",
                 "c3_physical_monitor.py", "c3_physical_update_check.sh"):
        shutil.copyfile(TOOLS / name, scripts_dir / name)
        # Ensure Linux line endings in the container build context.
        data = (scripts_dir / name).read_bytes().replace(b"\r\n", b"\n")
        (scripts_dir / name).write_bytes(data)
    rc, out = run(["docker", "build", "--platform", "linux/arm64", "-t", IMAGE, REHEARSAL])
    (RESULTS / "docker-build.log").write_text(out)
    if rc != 0:
        print(out[-4000:])
        return rc
    summary = {"bundle_sha256": __import__("hashlib").sha256(BUNDLE.read_bytes()).hexdigest(),
               "image": IMAGE, "scenarios": {}}
    for scenario in SCENARIOS:
        if scenario == "memory-pressure":
            FAKE_MEMINFO.write_text(NORMAL_MEMINFO, encoding="ascii")
        cmd = ["docker", "run", "--rm", "--platform", "linux/arm64",
               "--network", "none",
               "--tmpfs", "/mnt/UDISK:rw,exec,size=2048m",
               "--tmpfs", "/rom:ro",
               "-v", "%s:/opt/rehearsal/runtime.tar.gz:ro" % BUNDLE,
               ]
        if scenario == "memory-pressure":
            cmd += ["-v", "%s:/proc/meminfo:ro" % FAKE_MEMINFO,
                    "-v", "%s:/opt/fake_meminfo:rw" % FAKE_MEMINFO]
        cmd += [IMAGE, scenario]
        rc, out = run(cmd, timeout=1200)
        (RESULTS / (scenario + ".log")).write_text(out)
        result = None
        for line in out.splitlines():
            if line.startswith("REHEARSAL_RESULT_JSON:"):
                try:
                    result = json.loads(line.split(":", 1)[1])
                except Exception:
                    result = None
        summary["scenarios"][scenario] = {
            "rc": rc,
            "result": result,
            "log": str((RESULTS / (scenario + ".log")).relative_to(ROOT)),
        }
        print("%s rc=%s ok=%s" % (scenario, rc, result.get("ok") if result else None), flush=True)
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=2))
    all_ok = all(v["rc"] == 0 and v["result"] and v["result"].get("ok")
                 for v in summary["scenarios"].values())
    print("REHEARSAL_ALL_OK=%s" % all_ok)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
