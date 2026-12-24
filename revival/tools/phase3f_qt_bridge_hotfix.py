#!/usr/bin/env python3
"""Reversible overlay hotfix for physical vendor Qt bridge compatibility.

Installs the request-to-v0.14 adapter, the builder service wrapper, the
patched original FirmwareTools frontend chunk and the builder init command
change into slot B's writable overlay.  The pinned release tree and archive
are not modified.  Every original overlay target is snapshotted and can be
restored with --rollback.

No printer MCU, SonicPad SWU, slot A or USB write is performed.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import time

FRONTEND_REL = "usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js"
ADAPTER_REL = "usr/lib/sonicpad/phase3f_qt_bridge_compat.py"
WRAPPER_REL = "usr/lib/sonicpad/mcu_builder.service_compat.py"
INIT_REL = "etc/init.d/sonicpad-builder"
ORIGINAL_FRONTEND_SHA256 = "81a1a7157becb3ea98f90ca4b2eff82b736a97f0f632010650fd87b0896a7831"
OLD_INIT_CMD = "procd_set_param command $PROG -m mcu_builder.service --port 8070"
NEW_INIT_CMD = "procd_set_param command $PROG /usr/lib/sonicpad/mcu_builder.service_compat.py mcu_builder.service --port 8070"
OLD_SEARCH_START = '{key:"searchResult",value:function(){'
NEW_SEARCH_RESULT = (
    '{key:"searchResult",value:function(){var e=this;this.isRequestLoading=!0,this.searchCount++,'
    'this.$httpClient({method:"get",url:"".concat(this.$backBaseUrl,"/settings/printer/bin/?method=get_complie_klipper_result")}).then((function(a){'
    'var t=a.data;'
    'if("0000"==t.code&&t.data&&t.data.config_url){e.isRequestLoading=!1;e.isGenerareDialogShow=!1;e.searchCount=0;e.isExportDialogShow=!0;e.downloadUrl=t.data.config_url;e.$setLog("klipper mcu compile ok")}'
    'else if(t.data&&"failed"===t.data.status){e.isRequestLoading=!1;e.isGenerareDialogShow=!1;e.searchCount=0;e.$toast.fail(e.$t("Common.failure"));e.$setLog("klipper mcu compile fail: "+(t.data.error||"build failed"))}'
    'else if(e.searchCount<30){setTimeout((function(){return e.searchResult()}),6e3)}'
    'else{e.isRequestLoading=!1;e.isGenerareDialogShow=!1;e.searchCount=0;e.$toast.fail(e.$t("Common.failure"));e.$setLog("klipper mcu compile fail")}'
    '})).catch((function(){e.isRequestLoading=!1;e.isGenerareDialogShow=!1;e.searchCount=0;e.$toast.fail(e.$t("Common.failure"));e.$setLog("klipper mcu compile fail")}))}}'
)
OLD_LOCAL_START = '{key:"requestLocalBuild",value:function(e){'
NEW_REQUEST_LOCAL_BUILD = (
    '{key:"requestLocalBuild",value:function(e){var a=this;this.cancelTokenBuildFn&&this.cancelTokenBuildFn(),this.cancelTokenBuildFn=null,'
    'this.$httpClient({method:"post",url:"".concat(this.$backBaseUrl,"/settings/printer/bin/"),data:{method:"async_complie_klipper",params:{config_text:e,dn:this.dn,qt_request:this.qtRequest}},'
    'cancelToken:new this.$httpClient.prototype.CancelToken((function(e){a.cancelTokenBuildFn=e}))}).then((function(e){'
    'var t=(e&&e.data)||{};'
    'if("0000"!==t.code){a.isRequestLoading=!1;a.isGenerareDialogShow=!1;a.searchCount=0;a.$toast.fail(a.$t("Common.failure"));a.$setLog("klipper mcu compile fail: "+(t.msg||"request rejected"));return}'
    'setTimeout((function(){return a.searchResult()}),3e4)'
    '})).catch((function(){a.isRequestLoading=!1;a.isGenerareDialogShow=!1;a.searchCount=0;a.$toast.fail(a.$t("Common.failure"));a.$setLog("klipper mcu compile fail")}))}}'
)


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    return sha256_bytes(Path(path).read_bytes())


def patch_frontend_js(text):
    """Return (patched_text, already_patched); only exact known input accepted."""
    search_ok = NEW_SEARCH_RESULT in text
    local_ok = NEW_REQUEST_LOCAL_BUILD in text
    if search_ok and local_ok:
        return text, True
    if search_ok != local_ok:
        raise ValueError("frontend already has a partial Qt compatibility patch")
    a = text.find(OLD_SEARCH_START)
    if a < 0:
        raise ValueError("frontend searchResult method not found")
    b = text.find(',{key:"requestServerBuild"', a)
    if b < 0:
        raise ValueError("frontend requestServerBuild boundary not found")
    old_search = text[a:b]
    if "e.searchCount<30" not in old_search or 'klipper mcu compile fail' not in old_search:
        raise ValueError("unexpected original searchResult implementation")
    patched = text[:a] + NEW_SEARCH_RESULT + text[b:]
    c = patched.find(OLD_LOCAL_START)
    if c < 0:
        raise ValueError("frontend requestLocalBuild method not found")
    d = patched.find(',{key:"cancelGenerate"', c)
    if d < 0:
        raise ValueError("frontend cancelGenerate boundary not found")
    old_local = patched[c:d]
    if 'data:{method:"async_complie_klipper",params:{config_text:e,dn:this.dn}}' not in old_local:
        raise ValueError("unexpected original requestLocalBuild payload")
    patched = patched[:c] + NEW_REQUEST_LOCAL_BUILD + patched[d:]
    if NEW_SEARCH_RESULT not in patched or NEW_REQUEST_LOCAL_BUILD not in patched:
        raise ValueError("frontend patch verification failed")
    return patched, False


def atomic_write(path, data, mode):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".qt-hotfix-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, str(path))
    finally:
        try:
            if os.path.exists(tmp):
                os.unlink(tmp)
        except OSError:
            pass


def _target(root, rel):
    return Path(root) / rel.lstrip("/")


def _live_check(root, udisk):
    root = Path(root)
    release = root / "etc/sonicpad-release"
    if not release.is_file() or "runtime=rc4" not in release.read_text("utf-8"):
        raise ValueError("refusing hotfix: target is not the RC4 runtime")
    try:
        current = os.readlink(str(Path(udisk) / "sonicpad/current"))
    except OSError:
        raise ValueError("refusing hotfix: current release symlink missing")
    if current != "releases/rc4":
        raise ValueError("refusing hotfix: current release is not rc4 (%s)" % current)
    if str(root) == "/":
        if "root=/dev/mmcblk0p8" not in Path("/proc/cmdline").read_text("utf-8"):
            raise ValueError("refusing hotfix: current root is not slot B p8")


def _backup_row(backup_root, rel, existed, original, mode):
    row = {"rel": rel, "existed": existed, "original_mode": mode,
           "original_sha256": sha256_bytes(original) if existed else None}
    if existed:
        dest = Path(backup_root) / "files" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(original)
        os.chmod(str(dest), mode)
    return row


def apply(root, adapter_source, wrapper_source, backup_root=None, udisk="/mnt/UDISK",
          allow_unverified_target=False):
    if not allow_unverified_target:
        _live_check(root, udisk)
    if not backup_root:
        backup_root = os.path.join(
            udisk, "sonicpad/hotfix",
            "qt-bridge-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
    backup_root = Path(backup_root)
    backup_root.mkdir(parents=True, exist_ok=False)
    rows = []
    changed = []
    # 1. frontend JS
    js_path = _target(root, FRONTEND_REL)
    js_orig = js_path.read_bytes()
    if not allow_unverified_target and sha256_bytes(js_orig) != ORIGINAL_FRONTEND_SHA256:
        raise ValueError("original FirmwareTools frontend hash mismatch")
    js_new, already = patch_frontend_js(js_orig.decode("utf-8"))
    row = _backup_row(backup_root, FRONTEND_REL, True, js_orig,
                      stat.S_IMODE(js_path.stat().st_mode))
    row["changed"] = not already
    if not already:
        atomic_write(js_path, js_new.encode("utf-8"),
                     stat.S_IMODE(js_path.stat().st_mode))
        changed.append(FRONTEND_REL)
    rows.append(row)
    # 2. builder init command
    init_path = _target(root, INIT_REL)
    init_orig = init_path.read_bytes()
    init_text = init_orig.decode("utf-8")
    if init_text.count(NEW_INIT_CMD) == 1 and init_text.count(OLD_INIT_CMD) == 0:
        init_new, init_already = init_text, True
    elif init_text.count(OLD_INIT_CMD) == 1 and init_text.count(NEW_INIT_CMD) == 0:
        init_new, init_already = init_text.replace(OLD_INIT_CMD, NEW_INIT_CMD, 1), False
    else:
        raise ValueError("unexpected sonicpad-builder command line")
    row = _backup_row(backup_root, INIT_REL, True, init_orig,
                      stat.S_IMODE(init_path.stat().st_mode))
    row["changed"] = not init_already
    if not init_already:
        atomic_write(init_path, init_new.encode("utf-8"),
                     stat.S_IMODE(init_path.stat().st_mode))
        changed.append(INIT_REL)
    rows.append(row)
    # 3. adapter and wrapper modules (overlay files; normally absent)
    for rel, source, mode in (
            (ADAPTER_REL, adapter_source, 0o644),
            (WRAPPER_REL, wrapper_source, 0o755)):
        src = Path(source)
        if not src.is_file():
            raise ValueError("hotfix source missing: " + str(src))
        data = src.read_bytes()
        try:
            compile(data.decode("utf-8"), str(src), "exec")
        except SyntaxError as exc:
            raise ValueError("hotfix source syntax error: %s" % exc)
        path = _target(root, rel)
        existed = path.is_file()
        original = path.read_bytes() if existed else b""
        orig_mode = stat.S_IMODE(path.stat().st_mode) if existed else None
        row = _backup_row(backup_root, rel, existed, original, orig_mode)
        row["changed"] = True
        atomic_write(path, data, mode)
        rows.append(row)
        changed.append(rel)
    manifest = {
        "schema": "sonicpad-phase3f-qt-bridge-hotfix/1",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "backup_root": str(backup_root),
        "original_frontend_sha256": sha256_bytes(js_orig),
        "rows": rows,
    }
    (backup_root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"ok": True, "changed": changed, "manifest": manifest,
            "verify": verify(root)}


def verify(root):
    rows = []
    js_path = _target(root, FRONTEND_REL)
    try:
        text = js_path.read_text("utf-8")
        patched, already = patch_frontend_js(text)
        rows.append({"rel": FRONTEND_REL, "ok": already and patched == text,
                     "sha256": sha256_file(js_path)})
    except Exception as exc:
        rows.append({"rel": FRONTEND_REL, "ok": False, "reason": str(exc)})
    init_path = _target(root, INIT_REL)
    try:
        init_text = init_path.read_text("utf-8")
        rows.append({"rel": INIT_REL,
                     "ok": (init_text.count(NEW_INIT_CMD) == 1 and
                            init_text.count(OLD_INIT_CMD) == 0),
                     "sha256": sha256_file(init_path)})
    except Exception as exc:
        rows.append({"rel": INIT_REL, "ok": False, "reason": str(exc)})
    for rel, marker in ((ADAPTER_REL, "def adapt_qt_request_detail"),
                        (WRAPPER_REL, "from phase3f_qt_bridge_compat import")):
        path = _target(root, rel)
        try:
            data = path.read_text("utf-8")
            compile(data, str(path), "exec")
            rows.append({"rel": rel, "ok": marker in data,
                         "sha256": sha256_file(path)})
        except Exception as exc:
            rows.append({"rel": rel, "ok": False, "reason": str(exc)})
    return {"ok": all(r["ok"] for r in rows), "files": rows}


def rollback(root, backup_root):
    manifest = json.loads((Path(backup_root) / "manifest.json").read_text("utf-8"))
    restored = []
    for row in manifest["rows"]:
        rel = row["rel"]
        target = _target(root, rel)
        if row["existed"]:
            backup = Path(backup_root) / "files" / rel
            atomic_write(target, backup.read_bytes(), row["original_mode"])
            restored.append({"rel": rel, "restored": True})
        else:
            if target.exists():
                target.unlink()
            restored.append({"rel": rel, "removed": True})
    return {"ok": True, "restored": restored}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("apply", "verify", "status", "rollback"))
    ap.add_argument("--root", default="/")
    ap.add_argument("--udisk", default="/mnt/UDISK")
    ap.add_argument("--backup-root", default=None)
    ap.add_argument("--adapter-source", default=None)
    ap.add_argument("--wrapper-source", default=None)
    ap.add_argument("--allow-unverified-target", action="store_true")
    args = ap.parse_args(argv)
    if args.action == "apply":
        if not args.adapter_source or not args.wrapper_source:
            ap.error("--adapter-source and --wrapper-source are required for apply")
        result = apply(args.root, args.adapter_source, args.wrapper_source,
                       args.backup_root, args.udisk, args.allow_unverified_target)
    elif args.action in ("verify", "status"):
        result = verify(args.root)
    else:
        if not args.backup_root:
            ap.error("--backup-root is required for rollback")
        result = rollback(args.root, args.backup_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
