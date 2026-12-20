#!/usr/bin/env python3
"""Host-side orchestrator for the Phase 2C native ARM64 builder experiment.

This is prepared for a later approved physical phase. It is not run against the
real SonicPad in Phase 2C. `--dry-run` validates inputs and prints the exact
staging/run/cleanup plan without making an SSH connection.

No credentials are embedded. Host/user/identity are explicit arguments or
environment variables.
"""
import argparse
import hashlib
import json
import os
import shlex
import sys
import tarfile
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SOURCE = os.path.join(ROOT, "mcu_builder", "sources", "klipper-v0.14.0.tar.gz")
PINNED_SHA = "ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03"


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True)
    ap.add_argument("--user", default=os.environ.get("C6_DEVICE_USER", "root"))
    ap.add_argument("--identity", default=os.environ.get("C6_DEVICE_IDENTITY"))
    ap.add_argument("--port", type=int, default=22)
    ap.add_argument("--token", required=True)
    ap.add_argument("--config", default=os.path.join(ROOT, "tests", "phase2b", "configs", "stm32f401-64k-usart1.config"))
    ap.add_argument("--staging-dir", default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    if not args.token.replace("-", "").replace("_", "").isalnum():
        raise SystemExit("token must be alphanumeric")
    if sha256(SOURCE) != PINNED_SHA:
        raise SystemExit("pinned source archive hash mismatch")
    if not os.path.isfile(args.config):
        raise SystemExit("config missing")
    stage = args.staging_dir or tempfile.mkdtemp(prefix="c6-native-builder-")
    os.makedirs(stage, exist_ok=True)
    bundle = os.path.join(stage, "c6-native-builder-%s.tar.gz" % args.token)
    files = [
        "opt/sonicpad-mcu-builder/mcu_builder/__init__.py",
        "opt/sonicpad-mcu-builder/mcu_builder/core.py",
        "opt/sonicpad-mcu-builder/mcu_builder/constants.py",
        "opt/sonicpad-mcu-builder/mcu_builder/eligibility.py",
        "opt/sonicpad-mcu-builder/mcu_builder/elfcheck.py",
        "opt/sonicpad-mcu-builder/mcu_builder/profiles.py",
        "opt/sonicpad-mcu-builder/mcu_builder/service.py",
        "opt/sonicpad-mcu-builder/mcu_builder/routing_proxy.py",
        "opt/sonicpad-mcu-builder/mcu_builder/source.json",
        "opt/sonicpad-mcu-builder/mcu_builder/sources/klipper-v0.14.0.tar.gz",
        "opt/sonicpad-mcu-builder/bin/g++",
        "opt/sonicpad-mcu-builder/bin/elf2uf2-aarch64",
        "opt/sonicpad-mcu-builder/configs/stm32f401-64k-usart1.config",
        "opt/sonicpad-mcu-builder/c6_native_builder_runner.py",
        "opt/sonicpad-mcu-builder/c6_native_builder_cleanup.py",
    ]
    with tarfile.open(bundle, "w:gz") as tf:
        for rel in files:
            src = os.path.join(ROOT, rel[len("opt/sonicpad-mcu-builder/"):]) if rel.startswith("opt/sonicpad-mcu-builder/") else None
            # Map repository paths explicitly.
            if rel == "opt/sonicpad-mcu-builder/mcu_builder/sources/klipper-v0.14.0.tar.gz":
                src = SOURCE
            elif rel.startswith("opt/sonicpad-mcu-builder/bin/"):
                src = os.path.join(ROOT, "mcu_builder", "bin", os.path.basename(rel))
            elif rel == "opt/sonicpad-mcu-builder/configs/stm32f401-64k-usart1.config":
                src = args.config
            elif rel.startswith("opt/sonicpad-mcu-builder/c6_"):
                src = os.path.join(ROOT, "tools", "phase2c_native_builder", os.path.basename(rel))
            if not src or not os.path.isfile(src):
                raise SystemExit("missing staging file: %s" % rel)
            ti = tf.gettarinfo(src, arcname=rel)
            if rel.endswith("/bin/g++") or rel.endswith("/bin/elf2uf2-aarch64"):
                ti.mode = 0o755
            with open(src, "rb") as fh:
                tf.addfile(ti, fh)
        # Builder-owned cpp symlink to the vendor ARM cpp. Nothing under
        # /usr/bin is modified or replaced.
        ti = tarfile.TarInfo("opt/sonicpad-mcu-builder/bin/cpp")
        ti.type = tarfile.SYMTYPE
        ti.linkname = "/usr/share/gcc-arm-none-eabi/bin/arm-none-eabi-cpp"
        ti.mode = 0o777
        tf.addfile(ti)
    bundle_sha = sha256(bundle)
    remote_root = "/mnt/UDISK/c6-native-builder-" + args.token
    run_root = remote_root + "/run"
    run_cmd = ("/mnt/UDISK/sonicpad-runtime/python/bin/python3.12 "
               "%s/opt/sonicpad-mcu-builder/c6_native_builder_runner.py "
               "--token %s --root %s --builder-package %s/opt/sonicpad-mcu-builder "
               "--config %s/opt/sonicpad-mcu-builder/configs/stm32f401-64k-usart1.config "
               "--source %s/opt/sonicpad-mcu-builder/mcu_builder/sources/klipper-v0.14.0.tar.gz"
               % (remote_root, args.token, run_root, remote_root, remote_root, remote_root))
    plan = {
        "schema": "sonicpad-phase2c-native-builder-plan/1",
        "dry_run": bool(args.dry_run), "remote_root": remote_root,
        "bundle": bundle, "bundle_bytes": os.path.getsize(bundle), "bundle_sha256": bundle_sha,
        "source_sha256": PINNED_SHA, "config_sha256": sha256(args.config),
        "actions": [
            "verify no existing /mnt/UDISK/c6-native-builder-<token> and no symlink",
            "create owned root with mode 0700 and OWNER.json marker",
            "copy bundle, verify SHA-256, extract under owned root",
            "verify source SHA-256 before build",
            "run runner with private Python 3.12; build/validate/export under owned root",
            "capture result JSON; keep stock-service snapshots",
            "run ownership-checked cleanup" + ("" if not args.keep else " (keep requested for evidence)"),
        ],
        "ssh_commands": [],
    }
    ident = ["-i", args.identity] if args.identity else []
    host = ("%s@%s" % (args.user, args.host))
    plan["ssh_commands"] = [
        ["ssh", "-p", str(args.port)] + ident + [host,
         "set -eu; r=%s; test ! -e \"$r\"; test ! -L \"$r\"; mkdir -m 700 \"$r\"; "
         "printf '%%s\\n' '{\"magic\":\"SONICPAD_PHASE2C_NATIVE_BUILDER_OWNER\",\"token\":\"%s\"}' > \"$r/OWNER.json\"" % (remote_root, args.token)],
        ["scp", "-P", str(args.port)] + ident + [bundle, host + ":" + remote_root + "/bundle.tar.gz"],
        ["ssh", "-p", str(args.port)] + ident + [host,
         "set -eu; cd %s; sha256sum bundle.tar.gz; test \"$(sha256sum bundle.tar.gz | awk '{print $1}')\" = %s; tar -xzf bundle.tar.gz; %s" % (remote_root, bundle_sha, run_cmd)],
        ["ssh", "-p", str(args.port)] + ident + [host,
         "set -eu; if [ -e %s ]; then /mnt/UDISK/sonicpad-runtime/python/bin/python3.12 %s/opt/sonicpad-mcu-builder/c6_native_builder_cleanup.py --root %s --token %s; else echo root already cleaned by runner; fi" % (remote_root, remote_root, remote_root, args.token)],
    ]
    # The runner itself cleans unless --keep. The explicit cleanup above is the
    # idempotent fallback after evidence capture.
    print(json.dumps(plan, indent=2))
    if not args.dry_run:
        print("Refusing non-dry-run: Phase 2C prepared scripts only; physical execution requires separate approval.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
