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

import phase3h_rc6_hotfixes
import phase3h_rc7_boot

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
BUILDER_PATH_PREFIXES = ("/api/feedback/update_klipper_bin",
                         "/settings/printer/bin")
# First RC4 boot spent ~84 seconds in runtime_boot.sh before publishing
# runtime-ready.  Keep the service wait comfortably above that value; the
# old hard-coded 60-second bound let early init scripts return without ever
# registering a procd instance.
RUNTIME_WAIT_SECONDS = 300
OTA_ISOLATION_HOST = "upgrade-pkg-yjy.creality.com"
OTA_ISOLATION_MARKER = "etc/sonicpad-ota-isolation.json"
OTA_ALLOWED_METHODS = (
    "udisk_upgrade_file", "udisk_ignore_upgrade", "udisk_update_faq",
    "udisk_update_faq_cancel", "udisk_update_faq_complete",
    "udisk_display_upgrade", "restore_factory", "cancel_upgrade",
    "clear_upgrade", "get_system_upgrade_progess",
)
OTA_THINGSBOARD_MODULES = (
    "usr/share/klipper-brain/CrealityPrint/printer/master_cxthingsboard.cpython-37.so",
    "usr/share/klipper-brain/CrealityPrint/printer/multi_cxthingsboard.cpython-37.so",
    "usr/share/klipper-brain/CrealityPrint/printer/cxthingsboard.cpython-37.so",
)
ROUTING_PROXY_OTA_FLAG = "--ota-isolation"
ROUTING_PROXY_COMMAND_TAIL = (
    " --local-origin http://127.0.0.1 --local-port 80 --dynamic-origin")
ROUTING_PROXY_OTA_BLOCK = (
    '    OTA_FLAG=""\n'
    '    if [ -r "$CURRENT/builder/mcu_builder/routing_proxy.py" ] && \\\n'
    "       grep -q -- '--ota-isolation' \"$CURRENT/builder/mcu_builder/routing_proxy.py\" 2>/dev/null; then\n"
    '        OTA_FLAG="--ota-isolation"\n'
    '    fi\n'
)
BUILDER_LOCATIONS = """        # Firmware generation is on-device only: the Qt browser loads the UI
        # from 127.0.0.1, while LAN clients must not submit arbitrary builds.
        # nginx access checks $remote_addr, not a spoofable X-Forwarded-For.
        location ^~ /api/feedback/update_klipper_bin {
            allow 127.0.0.1;
            allow ::1;
            deny all;
            client_max_body_size 256k;
            proxy_pass http://127.0.0.1:8070;
            proxy_http_version 1.1;
            proxy_set_header Host $http_host;
            proxy_read_timeout 3600s;
        }
        location ^~ /settings/printer/bin {
            allow 127.0.0.1;
            allow ::1;
            deny all;
            client_max_body_size 256k;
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
    for name in ("phase3_release.py", "c3_lifecycle.py", "phase3_runtime_manager.py",
                 "printer_state.py", "service_control.py",
                 "legacy_moonraker_migration.py", "moonraker_config.py",
                 "phase3j_bootguide_compat.py",
                 "phase3j_klipper_config_check.py"):
        src = HERE / name
        require(src.is_file(), "missing runtime manager module: " + name)
        dest = libdir / name
        shutil.copy2(src, dest)
        dest.chmod(0o644)


def patch_one_init(path, is_moonraker, slot):
    text = path.read_text(encoding="utf-8")
    require("USE_PROCD=1\n" in text, "unexpected init script: " + str(path))
    gate = ("    i=0\n"
            "    while [ ! -f /mnt/UDISK/sonicpad/state/runtime-ready ] && [ \"$i\" -lt %d ]; do\n"
            "        sleep 1\n"
            "        i=$((i + 1))\n"
            "    done\n"
            "    [ -f /mnt/UDISK/sonicpad/state/runtime-ready ] || return 1\n"
            % RUNTIME_WAIT_SECONDS)
    if "state/runtime-ready" not in text:
        require(text.count("start_service() {\n") == 1,
                "unexpected start_service in " + str(path))
        text = text.replace("start_service() {\n",
                            "start_service() {\n" + gate, 1)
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
                   "PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 "
                   # The stock 2020 system CA store does not trust the
                   # Let's Encrypt issuer used by GitHub.  Python's default
                   # TLS context honours SSL_CERT_FILE; point it at the
                   # modern Mozilla bundle pinned inside the release runtime.
                   # Certificate and hostname verification stay fully enabled.
                   "SSL_CERT_FILE=$CURRENT/site/moonraker/certifi/cacert.pem "
                   "REQUESTS_CA_BUNDLE=$CURRENT/site/moonraker/certifi/cacert.pem")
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
    if not is_moonraker and slot > 1:
        old_uds = " -a /tmp/klippy_uds%d" % slot
        require(text.count(old_uds) == 1, "unexpected Klipper UDS command in " + str(path))
        text = text.replace(old_uds, old_uds + " -I /tmp/printer%d" % slot)
    if is_moonraker:
        old_cmd = "$CURRENT/moonraker/moonraker/moonraker.py -c "
        new_cmd = ("$CURRENT/moonraker/moonraker/moonraker.py "
                   "-d /mnt/UDISK/.sonicpad_moonraker/slot%d -c " % slot)
        require(text.count(old_cmd) == 1, "unexpected Moonraker command in " + str(path))
        text = text.replace(old_cmd, new_cmd)
        old_cond = 'if [[ "$md5" == "$MD5" || "$cfg_ver" != "$CFG_VERSION" ]]; then'
        new_cond = 'if [[ "$md5" == "$MD5" ]]; then'
        if old_cond in text:
            # Never replace a user-customized config only because its version
            # record is missing; migrate only the known stock default hash.
            text = text.replace(old_cond, new_cond)
    if "procd_set_param respawn" not in text:
        require(text.count("    procd_open_instance\n") == 1,
                "unexpected instance block in " + str(path))
        text = text.replace("    procd_open_instance\n",
                            "    procd_open_instance\n    procd_set_param respawn\n", 1)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def patch_init_scripts(tree):
    initdir = tree / "etc/init.d"
    for slot in range(1, 5):
        suffix = "" if slot == 1 else ".%d" % slot
        patch_one_init(initdir / ("moonraker_service" + suffix), True, slot)
        patch_one_init(initdir / ("klipper_service" + suffix), False, slot)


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


def patch_routing_proxy_init_text(init_text):
    """Make the OTA flag conditional on the active runtime's capability.

    RC7 activation can roll back to the RC4 runtime, whose routing_proxy has
    no ``--ota-isolation`` option.  The same init script must work for both:
    pass the flag only when the active module declares it.  Returning a tuple
    keeps this helper directly testable and idempotent.
    """
    flag = ROUTING_PROXY_OTA_FLAG
    command_tail = ROUTING_PROXY_COMMAND_TAIL
    block = ROUTING_PROXY_OTA_BLOCK
    if "OTA_FLAG" in init_text:
        require(init_text.count(block) == 1 and
                init_text.count(command_tail + " $OTA_FLAG") == 1 and
                init_text.startswith("#!/bin/sh"),
                "routing proxy OTA isolation block is malformed")
        return init_text, "already-patched"
    require(init_text.startswith("#!/bin/sh"),
            "routing proxy init lacks shebang")
    require(init_text.count("    procd_open_instance\n") == 1,
            "routing proxy procd_open_instance anchor not found exactly once")
    old_inline = command_tail + " " + flag
    if init_text.count(old_inline) == 1:
        init_text = init_text.replace(
            old_inline, command_tail + " $OTA_FLAG", 1)
    elif init_text.count(command_tail) == 1:
        init_text = init_text.replace(
            command_tail, command_tail + " $OTA_FLAG", 1)
    else:
        raise ValueError("routing proxy command line not in expected form")
    init_text = init_text.replace(
        "    procd_open_instance\n",
        block + "    procd_open_instance\n", 1)
    return init_text, "patched"


def enable_ota_isolation(tree):
    """Apply the RC6 online-OTA isolation policy to a freshly built rootfs tree.

    The vendor init scripts and manual USB SWU path are intentionally left
    untouched.  The online firmware check/download/install paths are disabled
    by the local routing proxy, the three ThingsBoard modules that bypass
    nginx are redirected to that same proxy, and the dedicated update package
    host is also mapped to a sink address as a secondary layer.
    """
    tree = Path(tree)
    init = tree / "etc/init.d/sonicpad-routing-proxy"
    require(init.is_file() and not init.is_symlink(),
            "routing proxy init script missing")
    init_text = init.read_text(encoding="utf-8")
    flag = "--ota-isolation"
    init_text, init_status = patch_routing_proxy_init_text(init_text)
    if init_status == "patched":
        init.write_text(init_text, encoding="utf-8")
        init.chmod(0o755)

    module_results = []
    old_ports = (b"8004/settings/system_upgrade", b"8003/settings/system_upgrade")
    new_value = b"8005/settings/system_upgrade"
    for rel in OTA_THINGSBOARD_MODULES:
        path = tree / rel
        require(path.is_file() and not path.is_symlink(),
                "ThingsBoard module missing: " + rel)
        before = path.read_bytes()
        counts = {old.decode("ascii"): before.count(old) for old in old_ports}
        already = before.count(new_value)
        old_total = sum(counts.values())
        if old_total == 3 and already == 0:
            after = before
            for old in old_ports:
                after = after.replace(old, new_value)
            require(after.count(new_value) == 3 and
                    sum(after.count(old) for old in old_ports) == 0,
                    "ThingsBoard OTA redirect assertion failed: " + rel)
            require(len(after) == len(before),
                    "ThingsBoard OTA redirect changed module length: " + rel)
            path.write_bytes(after)
            status = "patched"
        elif old_total == 0 and already == 3:
            after = before
            status = "already-patched"
        else:
            raise ValueError(
                "unexpected ThingsBoard OTA redirect markers in %s: old=%r new=%d" %
                (rel, counts, already))
        module_results.append({
            "path": rel,
            "status": status,
            "replacements": old_total,
            "old_counts": counts,
            "redirected_markers": after.count(new_value),
            "bytes": len(after),
            "sha256_before": hashlib.sha256(before).hexdigest(),
            "sha256_after": hashlib.sha256(after).hexdigest(),
            "same_length": len(before) == len(after),
        })

    hosts_path = tree / "etc/hosts"
    hosts_before = hosts_path.read_bytes() if hosts_path.is_file() else b""
    hosts_text = hosts_before.decode("utf-8")
    mappings = []
    for raw_line in hosts_text.splitlines():
        fields = raw_line.split("#", 1)[0].split()
        if len(fields) >= 2:
            mappings.extend((address, name) for name in fields[1:]
                            if name == OTA_ISOLATION_HOST for address in [fields[0]])
    if mappings and mappings != [("0.0.0.0", OTA_ISOLATION_HOST)]:
        raise ValueError("unexpected existing hosts mapping for update package host")
    if not mappings:
        if hosts_text and not hosts_text.endswith("\n"):
            hosts_text += "\n"
        hosts_text += "0.0.0.0 %s\n" % OTA_ISOLATION_HOST
        hosts_path.parent.mkdir(parents=True, exist_ok=True)
        hosts_path.write_text(hosts_text, encoding="utf-8")
        hosts_status = "patched"
    else:
        hosts_status = "already-patched"
    hosts_after = hosts_path.read_bytes()

    marker = {
        "schema": "sonicpad-ota-isolation/1",
        "policy": "disabled-online-creality-firmware-checks-downloads-and-installs",
        "enabled": True,
        "primary_enforcement": {
            "type": "local-routing-proxy",
            "service_flag": flag,
            "system_upgrade_path": "/settings/system_upgrade/",
            "firmware_upgrade_path": "/settings/firmware/upgrade/",
            "no_update_method": "get_system_upgrade_info",
            "no_update_response": "success-shaped zero-version payload with empty download URL",
            "deny_code": "1006",
        },
        "manual_usb_and_factory_allowlist": list(OTA_ALLOWED_METHODS),
        "blocked_online_examples": [
            "start_system_upgrade", "start_system_install",
            "download_system_upgrade_file", "get_upgrade_list",
            "get_firmware_upgrade_info", "download_firmware_upgrade_file",
        ],
        "thingsboard_redirected_modules": list(OTA_THINGSBOARD_MODULES),
        "secondary_hosts_sink": {
            "host": OTA_ISOLATION_HOST,
            "address": "0.0.0.0",
            "role": "defense-in-depth only; the policy does not depend on DNS or /etc/hosts",
        },
        "preserved": [
            "manual offline USB SWU (S99swupdate_autorun, swupdate_cmd*.sh, udisk_upgrade_file)",
            "vendor factory reset (restore_factory/recovery.sh)",
            "FEL/PhoenixSuit recovery",
            "Klipper/Moonraker, BootGuide generate/export and unrelated cloud features",
        ],
        "persistence": (
            "All policy files and the service flag are installed in the read-only "
            "SquashFS rootfs. Vendor factory reset clears /overlay/* and /mnt/UDISK/* "
            "only, so the policy returns unchanged after reboot and factory reset."
        ),
    }
    marker_path = tree / OTA_ISOLATION_MARKER
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    marker_path.write_text(
        json.dumps(marker, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    return {
        "schema": "sonicpad-ota-isolation-build/1",
        "enabled": True,
        "init_script": "etc/init.d/sonicpad-routing-proxy",
        "init_script_flag": flag,
        "init_script_status": init_status,
        "modules": module_results,
        "hosts": {
            "path": "etc/hosts",
            "status": hosts_status,
            "mapping": "0.0.0.0 " + OTA_ISOLATION_HOST,
            "sha256_before": hashlib.sha256(hosts_before).hexdigest(),
            "sha256_after": hashlib.sha256(hosts_after).hexdigest(),
        },
        "marker": OTA_ISOLATION_MARKER,
        "marker_sha256": hashlib.sha256(marker_path.read_bytes()).hexdigest(),
        "allowed_methods": list(OTA_ALLOWED_METHODS),
        "blocked_paths": ["/settings/system_upgrade/ (non-allowlisted)",
                          "/settings/firmware/upgrade/"],
        "service_args_include_flag": True,
        "service_flag_conditional_on_runtime_capability": True,
        "fallback_without_flag": True,
    }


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
        block, _ = patch_files_block(block)
        lines[start:end] = block.splitlines(keepends=True)
    # Guard every `/files` proxy, including alternative frontend ports (for
    # example Mainsail on 8819), so the BootGuide firmware check cannot be
    # bypassed through another nginx server block.
    updated, files_count = patch_files_block("".join(lines))
    require(files_count >= 1, "nginx /files proxy block not found")
    path.write_text(updated, encoding="utf-8")


def patch_files_block(block):
    """Route /files through the routing proxy so firmware copies can be guarded.

    The original vendor Django backend still performs config installs and
    non-firmware file operations. The proxy only intercepts BootGuide firmware
    copy_file requests, checks the generated manifest and verifies the copied
    bytes; everything else is forwarded unchanged.
    """
    lines = block.splitlines(keepends=True)
    count = 0
    i = 0
    while i < len(lines):
        if not re.match(r"^\s*location\s+/files\s*\{\s*$", lines[i]):
            i += 1
            continue
        depth = 0
        end = None
        for j in range(i, len(lines)):
            depth += lines[j].count("{") - lines[j].count("}")
            if j > i and depth == 0:
                end = j
                break
        require(end is not None, "nginx /files location is unbalanced")
        for j in range(i + 1, end):
            if re.match(r"^\s*proxy_pass\s+http://127\.0\.0\.1:8004;\s*$", lines[j]):
                lines[j] = lines[j].replace(":8004;", ":8005;", 1)
                count += 1
        i = end + 1
    return "".join(lines), count


def quarantine_legacy_mcu(tree):
    """Move legacy prebuilt MCU firmware out of the stock distribution path.

    The originals are retained inside the rootfs under a quarantine directory
    with a manifest. The original UI can still select printer models and
    install stock configs, but it can no longer accidentally copy an outdated
    v0.10.x binary as if it were the v0.14.0 host's matching firmware.
    """
    base = tree / "usr/share/klipper-brain"
    src = base / "printer_config/firmware"
    quarantine = base / "legacy-mcu-quarantine"
    if not src.is_dir():
        return {"status": "absent"}
    dest = quarantine / "firmware"
    if dest.exists():
        return {"status": "already-quarantined", "path": str(dest)}
    quarantine.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dest))
    assets = []
    for p in sorted(dest.rglob("*")):
        if not p.is_file():
            continue
        data = p.read_bytes()
        fmt = "intel-hex" if data[:1] == b":" else "raw-bin"
        assets.append({
            "path": str(p.relative_to(quarantine)).replace("\\", "/"),
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "format": fmt,
            "status": "legacy-quarantined",
            "reason": "prebuilt firmware older than pinned Klipper v0.14.0 host; not regenerated or compatibility-validated",
        })
    manifest = {
        "schema": "sonicpad-legacy-mcu-quarantine/1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "asset_count": len(assets),
        "total_bytes": sum(a["bytes"] for a in assets),
        "stock_ui_distribution_path": "/usr/share/klipper-brain/printer_config/firmware",
        "quarantined_path": "/usr/share/klipper-brain/legacy-mcu-quarantine/firmware",
        "policy": "blocked from stock UI distribution in RC2/RC3; config installs and Klipper v0.14.0 Generate/Export remain available",
        "assets": assets,
    }
    (quarantine / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (quarantine / "README.md").write_text(
        "# Legacy MCU firmware quarantine\n\n"
        "The official 1.0.6.54.20 rootfs contained prebuilt MCU firmware under\n"
        "`printer_config/firmware`. Those images were built from older Klipper\n"
        "versions (mostly v0.10.x, one Prusa lineage and newer vendor relabels)\n"
        "and were not regenerated or compatibility-validated against the\n"
        "Revival Klipper v0.14.0 host.\n\n"
        "RC2/RC3 move the directory here with its SHA-256 manifest so the stock\n"
        "BootGuide model list cannot accidentally distribute or line-flash an\n"
        "incompatible binary. The originals are retained unchanged. Printer\n"
        "model selection and config installation still use the stock config\n"
        "files at their original paths; firmware generation uses the local\n"
        "v0.14.0 MCU builder (Generate/Export in the original UI).\n\n"
        "This is reversible: moving `firmware` back to\n"
        "`printer_config/firmware` restores the stock behaviour, but those\n"
        "binaries must not be presented as v0.14.0 output.\n",
        encoding="utf-8")
    return {"status": "quarantined", "path": str(dest),
            "asset_count": len(assets), "total_bytes": manifest["total_bytes"],
            "manifest_sha256": hashlib.sha256(
                (quarantine / "manifest.json").read_bytes()).hexdigest()}


def install_bootguide_assets(tree, stage):
    """Install generated v0.14 BootGuide assets and their runtime manifest.

    The legacy originals stay under legacy-mcu-quarantine. Only files listed
    in the generated manifest are exposed at the stock firmware paths, and
    every copied asset is hash-verified against that manifest.
    """
    stage = Path(stage).resolve()
    src = stage / "firmware"
    manifest_path = stage / "bootguide-manifest.json"
    require(src.is_dir(), "BootGuide stage firmware directory missing: %s" % src)
    require(manifest_path.is_file(), "BootGuide stage manifest missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    require(manifest.get("schema") == "sonicpad-phase3f-bootguide-manifest/1",
            "unexpected BootGuide manifest schema")
    base = tree / "usr/share/klipper-brain"
    dest = base / "printer_config/firmware"
    require(not dest.exists(), "generated BootGuide destination already exists: %s" % dest)
    shutil.copytree(src, dest, symlinks=False)
    copied = 0
    for abs_path, rec in (manifest.get("assets") or {}).items():
        rel = rec["rel"]
        p = dest / rel
        require(p.is_file() and not p.is_symlink(), "generated BootGuide asset missing: %s" % rel)
        require(p.stat().st_size == rec["bytes"] and sha256_file(p) == rec["sha256"],
                "generated BootGuide asset hash mismatch: %s" % rel)
        copied += 1
    for abs_path, rec in (manifest.get("directory_assets") or {}).items():
        d = dest / rec["rel"]
        require(d.is_dir() and not d.is_symlink(), "generated BootGuide directory missing: %s" % rec["rel"])
        actual = sorted(p.name for p in d.iterdir() if p.is_file())
        expected = sorted((rec.get("files") or {}).keys())
        require(actual == expected, "generated BootGuide directory contents mismatch: %s" % rec["rel"])
        for name, frec in (rec.get("files") or {}).items():
            p = d / name
            require(p.stat().st_size == frec["bytes"] and sha256_file(p) == frec["sha256"],
                    "generated BootGuide directory member hash mismatch: %s/%s" % (rec["rel"], name))
    shutil.copy2(manifest_path, base / "bootguide-manifest.json")
    if (stage / "README.txt").is_file():
        shutil.copy2(stage / "README.txt", base / "bootguide-README.txt")
    return {"status": "installed",
            "asset_files": copied,
            "directory_assets": len(manifest.get("directory_assets") or {}),
            "manifest_sha256": sha256_file(base / "bootguide-manifest.json"),
            "manifest_path": "/usr/share/klipper-brain/bootguide-manifest.json",
            "models": len(manifest.get("models") or [])}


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


def install_seed(tree, archive, version, rootfs_version="1.0.6.54.22-rc2"):
    seed_dir = tree / "usr/share/sonicpad-runtime"
    seed_dir.mkdir(parents=True, exist_ok=True)
    seed_name = "sonicpad-release-%s.tar.gz" % version
    dest = seed_dir / seed_name
    shutil.copy2(archive, dest)
    digest = sha256_file(dest)
    (seed_dir / (seed_name + ".sha256")).write_text(digest + "\n", encoding="utf-8")
    (tree / "etc/sonicpad-release").write_text(
        "rootfs=%s\nruntime=%s\nbase=1.0.6.54.20\n" % (rootfs_version, version),
        encoding="ascii")
    return digest


KEY_FILES = (
    "etc/init.d/sonicpad-runtime", "etc/init.d/sonicpad-builder",
    "etc/init.d/sonicpad-routing-proxy", "etc/init.d/sonicpad-health",
    "etc/init.d/moonraker_service", "etc/init.d/klipper_service",
    "etc/nginx/nginx.conf", "etc/sonicpad-release", "etc/hosts",
    OTA_ISOLATION_MARKER,
    "usr/bin/sonicpad-release",
    "usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js",
    "usr/share/fluidd-pad/js/chunk-f2fa7d7e.5c8b7145.js",
    "usr/lib/sonicpad/runtime_boot.sh",
    "usr/lib/sonicpad/boot_gate.sh",
    "usr/lib/sonicpad/phase3h_overlay_migration.py",
    "usr/lib/sonicpad/overlay-managed/current/manifest.json",
    "usr/lib/sonicpad/phase3f_qt_bridge_compat.py",
    "usr/lib/sonicpad/mcu_builder.service_compat.py",
    "usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py",
    "usr/share/klipper-brain/printer_config/config/cx_printer.cfg",
)


def build_manifest(tree, args, seed_sha, release_sha, release_version):
    rootfs_version = str(getattr(args, "rootfs_version", ""))
    if rootfs_version.endswith("-rc10"):
        schema = "sonicpad-phase3q-rc10-rootfs/1"
    elif rootfs_version.endswith("-rc9"):
        schema = "sonicpad-phase3o-rc9-rootfs/1"
    elif rootfs_version.endswith("-rc8"):
        schema = "sonicpad-phase3n-rc8-rootfs/1"
    elif rootfs_version.endswith("-rc7"):
        schema = "sonicpad-phase3i-rc7-rootfs/1"
    elif rootfs_version.endswith("-rc6"):
        schema = "sonicpad-phase3h-rc6-rootfs/1"
    elif rootfs_version.endswith("-rc5"):
        schema = "sonicpad-phase3f-rc5-rootfs/1"
    elif rootfs_version.endswith("-rc3"):
        schema = "sonicpad-phase3e-rc3-rootfs/1"
    else:
        schema = "sonicpad-phase3d-rc2-rootfs/1"
    manifest = {
        "schema": schema,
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
        "nginx": ("port 80 and 8000 /settings -> proxy 8005; builder routes -> 8070 "
                  "loopback-only (allow 127.0.0.1/::1, deny all; 256k body limit); "
                  "Host forwarded"),
        "security": {
            "builder_routes": list(BUILDER_PATH_PREFIXES),
            "builder_routes_loopback_only": True,
            "builder_allowed_clients": ["127.0.0.1", "::1"],
            "builder_body_limit": "256k",
            "builder_methods": "unchanged (GET/POST proxied; no limit_except)",
            "runtime_data_dirs_mode": "0755 root-owned (runtime_boot.sh, non-recursive)",
            "udisk_mountpoint": "stock 1777 left unchanged; data dirs beneath it are tightened",
        },
        "files": {},
    }
    for rel in KEY_FILES:
        p = tree / rel
        if p.is_file():
            manifest["files"][rel] = {"bytes": p.stat().st_size,
                                      "sha256": sha256_file(p)}
    for name in ("phase3_release.py", "c3_lifecycle.py",
                 "phase3_runtime_manager.py", "printer_state.py",
                 "service_control.py", "legacy_moonraker_migration.py",
                 "moonraker_config.py", "health_supervisor.py"):
        p = tree / "usr/lib/sonicpad" / name
        manifest["files"]["usr/lib/sonicpad/" + name] = {
            "bytes": p.stat().st_size, "sha256": sha256_file(p)}
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--official-rootfs", type=Path, required=True,
                    help="official 1.0.6.54.20 rootfs extraction (tmp must be empty)")
    ap.add_argument("--release-archive", type=Path, required=True)
    ap.add_argument("--release-version", default="rc2")
    ap.add_argument("--rootfs-version", default="1.0.6.54.22-rc2")
    ap.add_argument("--tree", type=Path, required=True)
    ap.add_argument("--squashfs", type=Path)
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--bootguide-assets", type=Path,
                    help="stage directory produced by phase3f_bootguide_pipeline.py")
    ap.add_argument("--ota-isolation", action="store_true",
                    help="enable RC6 online-OTA isolation (manual USB/factory paths preserved)")
    ap.add_argument("--validated-hotfixes", action="store_true",
                    help="embed the validated RC4/RC5 Qt bridge and virtual_sdcard hotfixes")
    ap.add_argument("--rc7-architecture", "--rc8-architecture", "--rc9-architecture",
                    "--rc10-architecture",
                    dest="rc7_architecture", action="store_true",
                    help="install transactional boot activation and versioned overlay migration")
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
    ota_result = enable_ota_isolation(args.tree) if args.ota_isolation else None
    add_rc_symlinks(args.tree)
    seed_sha = install_seed(args.tree, archive, args.release_version,
                            args.rootfs_version)
    quarantine_result = quarantine_legacy_mcu(args.tree)
    bootguide_result = None
    if args.bootguide_assets:
        bootguide_result = install_bootguide_assets(
            args.tree, args.bootguide_assets)
    hotfix_result = None
    if args.validated_hotfixes:
        hotfix_result = phase3h_rc6_hotfixes.install(args.tree)
    rc7_result = None
    if args.rc7_architecture:
        require(args.validated_hotfixes,
                "--rc7-architecture requires --validated-hotfixes")
        require(args.release_version in ("rc7", "rc8", "rc9", "rc10") and
                args.rootfs_version.endswith("-" + args.release_version),
                "transactional architecture requires rc7/rc8/rc9/rc10 release + matching rootfs labels")
        rc7_result = phase3h_rc7_boot.install(
            args.tree, args.release_version, args.rootfs_version)
        import phase3j_bootguide_hotfix
        phase3j_bootguide_hotfix.install_rootfs(args.tree)
    manifest = build_manifest(args.tree, args, seed_sha, release_sha,
                              args.release_version)
    if ota_result is not None:
        manifest["ota_isolation"] = ota_result
    manifest["legacy_mcu_quarantine"] = quarantine_result
    if bootguide_result is not None:
        manifest["bootguide_assets"] = bootguide_result
    if hotfix_result is not None:
        manifest["validated_hotfixes"] = hotfix_result
    if rc7_result is not None:
        manifest[args.release_version + "_architecture"] = rc7_result
    manifest["tree"] = str(args.tree)
    if args.squashfs:
        out = args.squashfs.resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(out):
            require(args.force, "squashfs output exists; use --force")
            out.unlink()
        # Bound mksquashfs parallelism/cache so the offline build also works
        # reliably in the constrained WSL build environment (and on small
        # workstations) without exhausting RAM or starving WSL services.
        squash_opts = []
        processors = os.environ.get("SONICPAD_MKSQUASHFS_PROCESSORS", "4")
        memory = os.environ.get("SONICPAD_MKSQUASHFS_MEM", "768M")
        if processors:
            squash_opts += ["-processors", processors]
        if memory:
            squash_opts += ["-mem", memory]
        run(["mksquashfs", str(args.tree), str(out), "-comp", "gzip",
             "-b", "262144", "-noappend", "-no-progress", "-quiet"] +
            squash_opts)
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
