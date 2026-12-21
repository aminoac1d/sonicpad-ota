#!/usr/bin/env python3
"""Phase 2D host orchestrator for one controlled native ARM64 MCU build.

Default mode is a local dry-run: validate pinned files and print the plan. The
actual remote path requires --execute, --confirm-execute <token>, verified SSH
host identity and explicit host/user/credential arguments. Offline rehearsal
uses --offline-rehearsal with an isolated local SSH environment and test
scenarios. Test scenarios are refused unless --offline-rehearsal is set.

No passwords are embedded or logged. Use an identity file for OpenSSH or
PHASE2D_DEVICE_PASSWORD (or --password-env) with the PuTTY plink transport.
"""
import argparse
import base64
import gzip
import hashlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
ROOT_PREFIX = "sonicpad-phase2d-"
REMOTE_BASE = "/mnt/UDISK"
OWNERSHIP = os.path.join(HERE, "phase2d_ownership.py")
PID_FILE = "/tmp/phase2d-mock-stock.json"
TEST_SCENARIOS = ("success", "missing-runtime", "invalid-hashes", "compile-failure",
                  "memory-threshold", "thermal-threshold", "active-firmware-update",
                  "stock-loss", "ssh-disconnect", "interrupt-build", "existing-dir")
CONFIG_PATHS = [
    "/etc/hostname", "/etc/os-release", "/etc/inittab", "/etc/network/interfaces",
    "/etc/hosts", "/etc/profile", "/etc/init.d/klipper_service",
    "/etc/init.d/klipper_service.2", "/etc/init.d/moonraker_service",
    "/etc/init.d/browser", "/etc/init.d/cxwatchdog", "/etc/nginx/nginx.conf",
    "/usr/share/web/pad/main.qml", "/usr/share/fluidd-pad/index.html",
    "/mnt/UDISK/printer_config/printer.cfg", "/mnt/UDISK/printer_config/moonraker.conf",
]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def local_path_for(source_path):
    return os.path.join(REPO, source_path.replace("/", os.sep))


def load_pins(pins_path, runtime_bundle):
    with open(pins_path, "r", encoding="utf-8") as f:
        pins = json.load(f)
    if pins.get("schema") != "sonicpad-phase2d-pins/1":
        raise RuntimeError("pins schema mismatch")
    entries = []
    for e in pins.get("files", []):
        src = local_path_for(e["source_path"])
        if not os.path.isfile(src):
            raise RuntimeError("pinned local file missing: %s" % e["source_path"])
        if os.path.getsize(src) != e["bytes"] or sha256_file(src) != e["sha256"]:
            raise RuntimeError("pinned local file hash mismatch: %s" % e["source_path"])
        entries.append(dict(e, local_path=src))
    runtime = pins.get("runtime_archive")
    if not runtime or not os.path.isfile(runtime_bundle):
        raise RuntimeError("runtime bundle missing: %s" % runtime_bundle)
    if os.path.getsize(runtime_bundle) != runtime["bytes"] or sha256_file(runtime_bundle) != runtime["sha256"]:
        raise RuntimeError("runtime bundle hash mismatch")
    return pins, entries, runtime_bundle


def build_bundle(out_path, entries, runtime_bundle, pins_path, include_runtime=True):
    """Build a deterministic tar.gz of builder, configs, pins and runtime."""
    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w") as tf:
        def add_file(local, arcname, mode=0o644):
            if arcname.endswith("/bin/g++") or arcname.endswith("/bin/elf2uf2-aarch64"):
                mode = 0o755
            ti = tarfile.TarInfo(arcname)
            ti.size = os.path.getsize(local)
            ti.mode = mode
            ti.mtime = 0
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = ""
            with open(local, "rb") as f:
                tf.addfile(ti, f)
        for e in entries:
            target = e["target_path"]
            if target.startswith("builder/") or target.startswith("config/"):
                add_file(e["local_path"], target)
            elif target.startswith("scripts/"):
                # Scripts are uploaded separately and verified against the
                # manifest before the bootstrap runs.
                continue
        if include_runtime:
            add_file(runtime_bundle, "runtime.tar.gz")
        add_file(pins_path, "pins.json")
        ti = tarfile.TarInfo("builder/bin/cpp")
        ti.type = tarfile.SYMTYPE
        ti.linkname = "/usr/share/gcc-arm-none-eabi/bin/arm-none-eabi-cpp"
        ti.mode = 0o777
        ti.mtime = 0
        ti.uid = ti.gid = 0
        ti.uname = ti.gname = ""
        tf.addfile(ti)
    raw = tar_buf.getvalue()
    with open(out_path, "wb") as f:
        f.write(gzip.compress(raw, compresslevel=6, mtime=0))
    return sha256_file(out_path), os.path.getsize(out_path)


def make_manifest(token, entries, pins, runtime_bundle, runtime_info, config_relpath,
                  bundle_sha, pins_path, manifest_extra=None):
    files = []
    for e in entries:
        files.append({"path": e["target_path"], "type": "file",
                      "bytes": e["bytes"], "sha256": e["sha256"]})
    files.append({"path": "runtime.tar.gz", "type": "file",
                  "bytes": runtime_info["bytes"], "sha256": runtime_info["sha256"]})
    files.append({"path": "pins.json", "type": "file",
                  "bytes": os.path.getsize(pins_path),
                  "sha256": sha256_file(pins_path)})
    files.append({"path": "builder/bin/cpp", "type": "symlink",
                  "target": "/usr/share/gcc-arm-none-eabi/bin/arm-none-eabi-cpp"})
    post = []
    rp = pins.get("runtime_python")
    if rp:
        post.append({"path": rp["target_path"], "type": "file",
                     "bytes": rp["bytes"], "sha256": rp["sha256"]})
    if not any(e["path"] == config_relpath for e in files):
        raise RuntimeError("selected config not in manifest: %s" % config_relpath)
    manifest = {
        "schema": "sonicpad-phase2d-bundle/1",
        "token": token,
        "created_utc": utc_now(),
        "source": {
            "release": "v0.14.0",
            "commit": "c9559fa04ec6b11fb1a9a1610903546319fcf310",
            "archive_sha256": "ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03",
        },
        "config_relpath": config_relpath,
        "bundle_sha256": bundle_sha,
        "files": files,
        "post_extract": post,
    }
    if manifest_extra:
        manifest.update(manifest_extra)
    return manifest


class Transport(object):
    def __init__(self, args, known_hosts_file=None):
        self.args = args
        self.known_hosts_file = known_hosts_file
        self.password = None
        if args.transport == "plink":
            if args.password_env:
                self.password = os.environ.get(args.password_env)
            if not self.password:
                raise RuntimeError("missing plink password environment %s" % args.password_env)
        if not args.identity and args.transport == "openssh":
            raise RuntimeError("OpenSSH transport requires --identity")
        if not args.host_key_sha256:
            raise RuntimeError("--host-key-sha256 is required")

    def ssh_cmd(self, command):
        a = self.args
        if a.transport == "plink":
            cmd = [a.plink, "-ssh", "-batch", "-P", str(a.port),
                   "-hostkey", a.host_key_sha256, "-l", a.user]
            if self.password:
                cmd += ["-pw", self.password]
            cmd += [a.host, command]
            return cmd
        cmd = ["ssh", "-p", str(a.port), "-i", a.identity,
               "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
               "-o", "UserKnownHostsFile=" + self.known_hosts_file,
               "-o", "ConnectTimeout=15"]
        if getattr(a, "ssh_legacy_rsa", False):
            # Device dropbear/OpenSSH builds and the isolated rehearsal dropbear
            # only offer legacy RSA/SHA1 algorithms. Keep these opt-in.
            cmd += ["-o", "HostKeyAlgorithms=+ssh-rsa",
                    "-o", "PubkeyAcceptedAlgorithms=+ssh-rsa",
                    "-o", "MACs=+hmac-sha1",
                    "-o", "KexAlgorithms=+diffie-hellman-group14-sha1"]
        cmd += ["%s@%s" % (a.user, a.host), command]
        return cmd

    def run(self, command, stdin_bytes=None, stdin_file=None, timeout=120):
        p = subprocess.Popen(self.ssh_cmd(command), stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if stdin_file is not None:
            with open(stdin_file, "rb") as f:
                out, err = p.communicate(input=f.read(), timeout=timeout)
        else:
            out, err = p.communicate(input=stdin_bytes, timeout=timeout)
        return p.returncode, out, err

    def start(self, command, stdout_path, stderr_path):
        out = open(stdout_path, "wb")
        err = open(stderr_path, "wb")
        p = subprocess.Popen(self.ssh_cmd(command), stdin=subprocess.DEVNULL,
                             stdout=out, stderr=err)
        return p, out, err

    def run_python(self, script_text, args_text="", timeout=120, stdin_bytes=None):
        cmd = "cd / && /usr/bin/python3 - " + args_text
        return self.run(cmd, stdin_bytes=(script_text.encode("utf-8") if stdin_bytes is None else stdin_bytes),
                        timeout=timeout)


def verify_host_openssh(args, workdir):
    if args.known_hosts:
        kh = args.known_hosts
    else:
        cmd = ["ssh-keyscan", "-p", str(args.port), args.host]
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        if p.returncode != 0 or not p.stdout:
            raise RuntimeError("ssh-keyscan failed: %s" % p.stderr.decode("utf-8", "replace")[:300])
        kh = os.path.join(workdir, "known_hosts")
        with open(kh, "wb") as f:
            f.write(p.stdout)
    fp = subprocess.run(["ssh-keygen", "-lf", kh, "-E", "sha256"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
    text = fp.stdout.decode("utf-8", "replace")
    if args.host_key_sha256 not in text:
        raise RuntimeError("SSH host key fingerprint mismatch; got: %s" % text[:500])
    return kh


def remote_script_read(files):
    paths = json.dumps(list(files))
    return ("import hashlib, json, os\n"
            "paths = " + paths + "\n"
            "out = {}\n"
            "for p in paths:\n"
            "    if os.path.isfile(p) and not os.path.islink(p):\n"
            "        h = hashlib.sha256()\n"
            "        with open(p, 'rb') as f:\n"
            "            for c in iter(lambda: f.read(1 << 20), b''):\n"
            "                h.update(c)\n"
            "        out[p] = {'present': True, 'bytes': os.path.getsize(p), 'sha256': h.hexdigest()}\n"
            "    else:\n"
            "        out[p] = {'present': False, 'symlink': os.path.islink(p)}\n"
            "print(json.dumps(out, sort_keys=True))\n")


def collect_hashes(transport, paths):
    rc, out, err = transport.run_python(remote_script_read(paths))
    if rc != 0:
        raise RuntimeError("remote hash collector failed: %s" % err.decode("utf-8", "replace")[-500:])
    lines = [l for l in out.decode("utf-8", "replace").splitlines() if l.strip()]
    return json.loads(lines[-1])


def root_abs(token):
    return REMOTE_BASE + "/" + ROOT_PREFIX + token


def root_exists(transport, root):
    rc, out, err = transport.run("sh -c " + shlex.quote('if [ -e "$1" ] || [ -L "$1" ]; then echo EXISTS; else echo ABSENT; fi') + " sh " + shlex.quote(root))
    if rc != 0:
        raise RuntimeError("root existence check failed")
    return b"EXISTS" in out


def upload_file(transport, local_path, remote_path, expected_sha, timeout=600):
    rc, out, err = transport.run("set -eu; umask 077; cat > " + shlex.quote(remote_path),
                                 stdin_file=local_path, timeout=timeout)
    if rc != 0:
        raise RuntimeError("upload failed %s: %s" % (remote_path, err.decode("utf-8", "replace")[-300:]))
    rc, out, err = transport.run("sha256sum " + shlex.quote(remote_path))
    if rc != 0:
        raise RuntimeError("remote hash failed %s" % remote_path)
    got = out.decode("utf-8", "replace").split()[0]
    if got != expected_sha:
        raise RuntimeError("remote hash mismatch %s" % remote_path)


def wait_for_worker_started(transport, root, timeout=180):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        rc, out, err = transport.run("cat " + shlex.quote(root + "/OWNER.json"))
        if rc == 0:
            try:
                m = json.loads(out.decode("utf-8", "replace"))
                last = m
                if m.get("worker_pid") and m.get("phase") == "worker_started":
                    return m
            except Exception:
                pass
        time.sleep(1.0)
    raise RuntimeError("timeout waiting for worker start; last marker=%r" % last)


def trigger_stock_loss(transport):
    script = ("import json, os, signal\n"
              "p='/tmp/phase2d-mock-stock.json'\n"
              "d=json.load(open(p))\n"
              "targets=[x for x in d.get('processes', []) if x.get('kind')=='moonraker']\n"
              "if not targets: raise SystemExit('no mock moonraker')\n"
              "pid=int(targets[0]['pid'])\n"
              "os.kill(pid, signal.SIGTERM)\n"
              "print(json.dumps({'killed': pid}))\n")
    rc, out, err = transport.run_python(script)
    if rc != 0:
        raise RuntimeError("test stock-loss trigger failed: %s" % err.decode("utf-8", "replace")[-300:])
    return json.loads(out.decode("utf-8", "replace").splitlines()[-1])


def trigger_signal(transport, pid, sig=15):
    script = ("import os, signal, sys\n"
              "os.kill(%d, %d)\n"
              "print('SIGNALED')\n") % (int(pid), int(sig))
    rc, out, err = transport.run_python(script)
    if rc != 0:
        raise RuntimeError("test signal trigger failed")
    return True


def recover_root(transport, token):
    root = root_abs(token)
    if not root_exists(transport, root):
        return {"cleanup_ok": True, "root_absent": True, "already_absent": True,
                "output": ""}
    with open(OWNERSHIP, "r", encoding="utf-8") as f:
        script = f.read()
    args = "--cleanup --root %s --token %s" % (shlex.quote(root), shlex.quote(token))
    try:
        rc, out, err = transport.run_python(script, args_text=args, timeout=300)
        output = (out + err).decode("utf-8", "replace")
    except Exception as e:
        rc, output = 255, "recovery transport error: %r" % (e,)
    exists = root_exists(transport, root)
    # If the original remote bootstrap completed its own finally cleanup while
    # the recovery connection was in flight, the root may disappear shortly.
    # A refused marker mismatch must not be retried/deleted.
    if exists and "CLEANUP_REFUSED" not in output:
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline and exists:
            time.sleep(0.5)
            try:
                exists = root_exists(transport, root)
            except Exception:
                break
    return {"cleanup_ok": not exists, "root_absent": not exists,
            "already_absent": False, "rc": rc, "output": output[-1000:]}


def decode_evidence(args, result, evidence_dir):
    if not result or not result.get("evidence_tar_gz_b64"):
        return None
    raw = base64.b64decode(result["evidence_tar_gz_b64"])
    expected = result.get("evidence_sha256")
    if expected and sha256_bytes(raw) != expected:
        raise RuntimeError("evidence tar hash mismatch")
    os.makedirs(evidence_dir, exist_ok=True)
    evdir = os.path.join(evidence_dir, "evidence")
    os.makedirs(evdir, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tf:
        for m in tf.getmembers():
            name = m.name
            if name.startswith("/") or ".." in name.split("/") or not m.isfile():
                raise RuntimeError("unsafe evidence member: %r" % name)
            target = os.path.join(evdir, name)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with tf.extractfile(m) as src, open(target, "wb") as out:
                out.write(src.read())
    return {"raw_sha256": sha256_bytes(raw), "bytes": len(raw),
            "extracted_to": evdir,
            "files": sorted(os.path.relpath(os.path.join(dp, f), evdir).replace(os.sep, "/")
                            for dp, _, fs in os.walk(evdir) for f in fs)}


def parse_final_result(text):
    for line in reversed(text.splitlines()):
        if line.startswith("PHASE2D_FINAL_JSON "):
            return json.loads(line[len("PHASE2D_FINAL_JSON "):])
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True)
    ap.add_argument("--port", type=int, default=22)
    ap.add_argument("--user", default="root")
    ap.add_argument("--identity", default=None)
    ap.add_argument("--transport", choices=("openssh", "plink"), default="openssh")
    ap.add_argument("--plink", default=r"C:\Program Files\PuTTY\plink.exe")
    ap.add_argument("--password-env", default="PHASE2D_DEVICE_PASSWORD")
    ap.add_argument("--host-key-sha256", required=True)
    ap.add_argument("--known-hosts", default=None)
    ap.add_argument("--ssh-legacy-rsa", action="store_true")
    ap.add_argument("--token", required=True)
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--confirm-execute", default=None)
    ap.add_argument("--offline-rehearsal", action="store_true")
    ap.add_argument("--test-scenario", default=None, choices=TEST_SCENARIOS)
    ap.add_argument("--recover-only", action="store_true")
    ap.add_argument("--runtime-bundle", default=os.path.join(REPO, "..", "..", "..", "..", "artifacts", "phase0c3", "runtime-bundle-c3.tar.gz"))
    ap.add_argument("--pins", default=os.path.join(HERE, "pins.json"))
    ap.add_argument("--evidence-dir", default=None)
    ap.add_argument("--test-fixture-dir", default="/tmp/phase2d-fixtures")
    ap.add_argument("--sentinel-path", action="append", default=[])
    ap.add_argument("--timeout", type=float, default=1800)
    ap.add_argument("--cleanup-only-token", default=None)
    args = ap.parse_args(argv)
    # Confirmation is mandatory for any remote action.
    if args.execute:
        if not args.confirm_execute or args.confirm_execute != args.token:
            print("Refusing execution: --confirm-execute must equal the token", file=sys.stderr)
            return 2
    else:
        if args.confirm_execute:
            print("--confirm-execute is only valid with --execute", file=sys.stderr)
            return 2
    if args.offline_rehearsal and args.host not in ("127.0.0.1", "localhost", "::1"):
        print("Offline rehearsal requires a localhost SSH target", file=sys.stderr)
        return 2
    if args.test_scenario and not args.offline_rehearsal:
        print("Test scenarios require --offline-rehearsal", file=sys.stderr)
        return 2
    scenario = args.test_scenario or "success"
    if args.recover_only and not args.offline_rehearsal:
        # Offline recovery test mode; physical recovery is allowed only with
        # the same explicit confirmation path.
        pass
    if args.offline_rehearsal and args.sentinel_path:
        pass
    evidence_dir = args.evidence_dir or tempfile.mkdtemp(prefix="phase2d-host-")
    os.makedirs(evidence_dir, exist_ok=True)
    workdir = tempfile.mkdtemp(prefix="phase2d-host-work-")
    summary = {
        "schema": "sonicpad-phase2d-host-summary/1",
        "token": args.token, "host": args.host, "port": args.port,
        "mode": "execute" if args.execute else "dry-run",
        "offline_rehearsal": args.offline_rehearsal, "scenario": scenario,
        "started_utc": utc_now(), "physical_device_touched": False,
    }
    try:
        if args.execute:
            if args.transport == "openssh":
                kh = verify_host_openssh(args, workdir)
            else:
                kh = None
            transport = Transport(args, known_hosts_file=kh)
        else:
            transport = None
        if args.recover_only:
            if not args.execute:
                raise RuntimeError("--recover-only requires --execute")
            rec = recover_root(transport, args.token)
            summary["recovery"] = rec
            summary["passed"] = bool(rec.get("cleanup_ok") and rec.get("root_absent"))
            summary["physical_device_touched"] = not args.offline_rehearsal
            print(json.dumps(summary, indent=2, sort_keys=True))
            return 0 if summary["passed"] else 1
        pins, entries, runtime_bundle = load_pins(args.pins, args.runtime_bundle)
        runtime_info = pins["runtime_archive"]
        # Local test fixtures/config substitution.
        if scenario == "compile-failure":
            if args.offline_rehearsal:
                config_rel = "config/phase2d-bad.config"
            else:
                raise RuntimeError("compile-failure scenario requires offline rehearsal")
        else:
            config_rel = "config/stm32f401-64k-usart1.config"
        bundle_path = os.path.join(workdir, "bundle.tar.gz")
        include_runtime = scenario != "missing-runtime"
        bundle_sha, bundle_bytes = build_bundle(bundle_path, entries, runtime_bundle, args.pins,
                                                include_runtime=include_runtime)
        manifest = make_manifest(args.token, entries, pins, runtime_bundle, runtime_info,
                                 config_rel, bundle_sha, args.pins,
                                 manifest_extra={"offline_rehearsal": bool(args.offline_rehearsal),
                                                 "test_fixture_dir": args.test_fixture_dir if args.offline_rehearsal else None})
        manifest_path = os.path.join(workdir, "MANIFEST.json")
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, sort_keys=True)
        manifest_sha = sha256_file(manifest_path)
        summary["bundle"] = {"bytes": bundle_bytes, "sha256": bundle_sha,
                             "manifest_sha256": manifest_sha,
                             "included_runtime": include_runtime}
        summary["config_relpath"] = config_rel
        summary["evidence_dir"] = evidence_dir
        summary["files"] = [{"path": e["target_path"], "sha256": e["sha256"],
                             "bytes": e["bytes"]} for e in entries]
        summary["dry_run_plan"] = {
            "root": root_abs(args.token),
            "script_uploads": [e["target_path"] for e in entries if e["target_path"].startswith("scripts/")],
            "bundle_upload": "bundle.tar.gz",
            "manifest_upload": "MANIFEST.json",
            "bootstrap_command": "/usr/bin/python3 %s/scripts/phase2d_bootstrap.py --root ... --token ... --manifest-sha256 %s --bundle-sha256 %s --config-relpath %s%s" %
                                 (root_abs(args.token), manifest_sha, bundle_sha, config_rel,
                                  " --offline-rehearsal" if args.offline_rehearsal else ""),
        }
        if not args.execute:
            print(json.dumps(summary, indent=2, sort_keys=True))
            return 0
        root = root_abs(args.token)
        summary["physical_device_touched"] = not args.offline_rehearsal
        before_config = collect_hashes(transport, CONFIG_PATHS)
        before_sentinel = collect_hashes(transport, args.sentinel_path) if args.sentinel_path else {}
        summary["config_hashes_before"] = before_config
        summary["sentinel_hashes_before"] = before_sentinel
        # Create owned root using the same strict ownership module.
        with open(OWNERSHIP, "r", encoding="utf-8") as f:
            ownership_src = f.read()
        rc, out, err = transport.run_python(ownership_src, args_text="--create --token %s --creator host-orchestrator" % shlex.quote(args.token))
        create_output = (out + err).decode("utf-8", "replace")
        summary["create_output"] = create_output[-1000:]
        if rc != 0:
            summary["create_failed"] = True
            if scenario == "existing-dir" and args.offline_rehearsal:
                summary["expected_refusal_observed"] = True
                after_config = collect_hashes(transport, CONFIG_PATHS)
                after_sentinel = collect_hashes(transport, args.sentinel_path) if args.sentinel_path else {}
                summary["config_hashes_after"] = after_config
                summary["sentinel_hashes_after"] = after_sentinel
                preserved = root_exists(transport, root)
                summary["root_absent"] = not preserved
                summary["existing_root_preserved"] = preserved
                summary["config_unchanged"] = (before_config == after_config)
                summary["sentinel_unchanged"] = (before_sentinel == after_sentinel)
                summary["passed"] = bool(preserved and summary["config_unchanged"] and summary["sentinel_unchanged"])
                summary["finished_utc"] = utc_now()
                with open(os.path.join(evidence_dir, "host-summary.json"), "w", encoding="utf-8") as f:
                    json.dump(summary, f, indent=2, sort_keys=True)
                print("PHASE2D_HOST_SUMMARY " + json.dumps(
                    {k: v for k, v in summary.items() if k not in ("config_hashes_before", "config_hashes_after",
                                                                   "sentinel_hashes_before", "sentinel_hashes_after")}, sort_keys=True))
                return 0 if summary["passed"] else 1
            raise RuntimeError("owned-root creation refused: %s" % create_output[-500:])
        root_created = True
        summary["root_created"] = True
        # Prepare directories and upload manifest, scripts, bundle.
        rc, out, err = transport.run("set -eu; mkdir -p " + shlex.quote(root + "/scripts"))
        if rc != 0:
            raise RuntimeError("could not create scripts directory")
        upload_file(transport, manifest_path, root + "/MANIFEST.json", manifest_sha)
        for e in entries:
            if e["target_path"].startswith("scripts/"):
                upload_file(transport, e["local_path"], root + "/" + e["target_path"], e["sha256"])
        upload_file(transport, bundle_path, root + "/bundle.tar.gz", bundle_sha, timeout=900)
        summary["transfer_hashes_verified"] = True
        if scenario == "invalid-hashes":
            # Simulate corruption after transfer verification; bootstrap must
            # reject the bundle hash and clean up.
            script = ("import sys\n"
                      "p=%r\n"
                      "with open(p,'ab') as f: f.write(b'X')\n"
                      "print('CORRUPTED')\n") % (root + "/bundle.tar.gz")
            rc, out, err = transport.run_python(script)
            if rc != 0:
                raise RuntimeError("test corruption failed")
        # Build bootstrap arguments.
        boot_args = ["--root", root, "--token", args.token,
                     "--manifest-sha256", manifest_sha, "--bundle-sha256", bundle_sha,
                     "--config-relpath", config_rel]
        if args.offline_rehearsal:
            fixture = args.test_fixture_dir
            thermal = "thermal-hot" if scenario == "thermal-threshold" else "thermal-normal"
            update_state = "update-active" if scenario == "active-firmware-update" else "update-clean"
            boot_args += ["--offline-rehearsal",
                          "--test-thermal-root", fixture + "/" + thermal,
                          "--test-hwmon-root", fixture + "/hwmon-empty",
                          "--test-fw-printenv", fixture + "/fw_printenv-ok",
                          "--test-update-state-dir", fixture + "/" + update_state,
                          "--test-proc-root", fixture + "/fake-proc"]
            if scenario == "memory-threshold":
                boot_args += ["--test-meminfo", fixture + "/meminfo-low"]
        boot_cmd = "cd / && /usr/bin/python3 %s/scripts/phase2d_bootstrap.py %s" % (
            root, " ".join(shlex.quote(x) for x in boot_args))
        out_path = os.path.join(evidence_dir, "bootstrap.stdout.log")
        err_path = os.path.join(evidence_dir, "bootstrap.stderr.log")
        p, out_fh, err_fh = transport.start(boot_cmd, out_path, err_path)
        summary["bootstrap_pid"] = p.pid
        disconnect = scenario == "ssh-disconnect"
        triggered = False
        start = time.monotonic()
        while p.poll() is None:
            if time.monotonic() - start > args.timeout:
                p.kill()
                summary["timeout"] = True
                break
            if not triggered and scenario in ("stock-loss", "interrupt-build", "ssh-disconnect"):
                try:
                    marker = wait_for_worker_started(transport, root, timeout=min(300, max(30, args.timeout - 30)))
                except Exception:
                    time.sleep(1)
                    continue
                if scenario == "stock-loss":
                    summary["stock_loss_trigger"] = trigger_stock_loss(transport)
                elif scenario == "interrupt-build":
                    trigger_signal(transport, marker.get("bootstrap_pid") or marker.get("pid") or 0, 15)
                    summary["interrupt_trigger"] = {"bootstrap_pid": marker.get("bootstrap_pid")}
                elif scenario == "ssh-disconnect":
                    # Close only the host transport; the remote monitor either
                    # completes/cleans or the recovery path terminates it.
                    p.kill()
                    summary["ssh_disconnect_triggered"] = True
                triggered = True
        try:
            p.wait(timeout=10)
        except Exception:
            pass
        try:
            out_fh.close()
            err_fh.close()
        except Exception:
            pass
        stdout_text = open(out_path, "rb").read().decode("utf-8", "replace")
        stderr_text = open(err_path, "rb").read().decode("utf-8", "replace")
        result = parse_final_result(stdout_text)
        summary["bootstrap_rc"] = p.returncode
        summary["bootstrap_stdout_bytes"] = os.path.getsize(out_path)
        summary["bootstrap_stderr_tail"] = stderr_text[-1000:]
        if not disconnect:
            summary["result"] = result
            if result:
                summary["result_summary"] = {k: v for k, v in result.items()
                                             if k != "evidence_tar_gz_b64"}
                try:
                    summary["evidence"] = decode_evidence(args, result, evidence_dir)
                except Exception as e:
                    summary["evidence_decode_error"] = str(e)
        else:
            summary["result"] = None
        # Always attempt recovery if the owned root is still present.
        rec = recover_root(transport, args.token)
        summary["recovery"] = rec
        after_config = collect_hashes(transport, CONFIG_PATHS)
        after_sentinel = collect_hashes(transport, args.sentinel_path) if args.sentinel_path else {}
        summary["config_hashes_after"] = after_config
        summary["sentinel_hashes_after"] = after_sentinel
        config_ok = before_config == after_config
        sentinel_ok = before_sentinel == after_sentinel
        summary["config_unchanged"] = config_ok
        summary["sentinel_unchanged"] = sentinel_ok
        cleanup_ok = bool(rec.get("cleanup_ok") and rec.get("root_absent"))
        summary["cleanup_ok"] = cleanup_ok
        summary["root_absent"] = rec.get("root_absent")
        if disconnect:
            observed_expected = cleanup_ok
        elif scenario == "success":
            observed_expected = bool(result and result.get("ok") and result.get("cleanup_ok") and cleanup_ok)
        elif scenario in ("missing-runtime", "invalid-hashes", "compile-failure",
                          "memory-threshold", "thermal-threshold", "active-firmware-update",
                          "stock-loss", "interrupt-build"):
            observed_expected = bool((result is None or not result.get("ok")) and cleanup_ok)
        elif scenario == "existing-dir":
            observed_expected = False
        else:
            observed_expected = False
        summary["passed"] = bool(observed_expected and config_ok and sentinel_ok)
        summary["finished_utc"] = utc_now()
        with open(os.path.join(evidence_dir, "host-summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, sort_keys=True)
        # Machine-readable line for a driver without printing the large result.
        public_summary = {k: v for k, v in summary.items()
                          if k not in ("result", "config_hashes_before", "config_hashes_after",
                                       "sentinel_hashes_before", "sentinel_hashes_after")}
        print("PHASE2D_HOST_SUMMARY " + json.dumps(public_summary, sort_keys=True))
        return 0 if summary["passed"] else 1
    except Exception as e:
        summary["error"] = "%s: %s" % (type(e).__name__, e)
        summary["passed"] = False
        summary["finished_utc"] = utc_now()
        if args.execute and "transport" in locals() and transport is not None:
            try:
                summary["recovery"] = recover_root(transport, args.token)
            except Exception as re:
                summary["recovery_error"] = str(re)
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 1
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
