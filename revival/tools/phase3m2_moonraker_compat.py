#!/usr/bin/env python3
"""Phase 3M.2 local Moonraker compatibility (history + timelapse export).

No Moonraker source is edited.  The release's sitecustomize installs an import
hook which applies these small, read-mostly adapters after upstream modules are
imported:

* ``/server/history/list_objs`` alias used by the stock Creality backend
  (``printer/cxprinter``) and stock-compatible ``count`` semantics for the
  history list endpoints.  The SQL history database remains the sole history
  store; no row is written or synthesized here.
* A derived, atomic per-slot ``printerN_totaltime`` mirror from authoritative
  Moonraker ``job_totals.total_print_time``.  This is the legacy local
  consumer file; the stock PrintStats writer is not revived as a second writer.
* A minimal fix for the inherited ``saveFramesZip`` ``NameError`` (undefined
  ``filename_extend``) in the stock-identical timelapse component, using the
  existing Moonraker frame/render pipeline with robust paths/cleanup.
"""
import glob
import json
import logging
import os
from pathlib import Path
import sys
import threading
import time
from datetime import datetime
from zipfile import ZipFile

_LOCK = threading.Lock()


def _udisk():
    return Path(os.environ.get("SONICPAD_UDISK", "/mnt/UDISK"))


def _slot_from_server(server):
    try:
        port = int(getattr(server, "port", 0))
    except (TypeError, ValueError):
        port = 0
    if 7125 <= port <= 7128:
        return port - 7124
    argv = list(sys.argv)
    for idx, item in enumerate(argv):
        if item in ("-c", "--configfile") and idx + 1 < len(argv):
            candidate = argv[idx + 1]
            if "printer_config" in candidate:
                tail = candidate.split("printer_config", 1)[1]
                digits = ""
                for ch in tail:
                    if ch.isdigit():
                        digits += ch
                    else:
                        break
                return int(digits) if digits and 1 <= int(digits) <= 4 else 1
    return None


def write_totaltime_mirror(slot, job_totals, udisk=None):
    """Atomically write legacy per-slot active print minutes from history totals."""
    try:
        slot = int(slot)
    except (TypeError, ValueError):
        return None
    if slot < 1 or slot > 4 or not isinstance(job_totals, dict):
        return None
    try:
        total_print_time = float(job_totals.get("total_print_time", 0) or 0)
    except (TypeError, ValueError):
        return None
    if total_print_time < 0 or total_print_time != total_print_time:
        return None
    value = int(total_print_time / 60.0)
    base = _udisk() if udisk is None else Path(udisk)
    target = base / ".crealityprint" / ("printer%d_totaltime" % slot)
    tmp = target.with_name(".%s.phase3m2.%d.tmp" % (target.name, os.getpid()))
    with _LOCK:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(str(tmp), "w", encoding="ascii") as fh:
                fh.write(str(value))
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(str(tmp), 0o644)
            os.replace(str(tmp), str(target))
            return value
        except OSError as exc:
            logging.warning("phase3m2 totaltime mirror write failed: %s", exc)
            return None
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass


def _write_from_history(history):
    try:
        slot = _slot_from_server(getattr(history, "server", None))
        if slot is None:
            return None
        return write_totaltime_mirror(slot, getattr(history, "job_totals", None))
    except Exception:
        logging.exception("phase3m2 totaltime mirror update failed")
        return None


async def _count_history_jobs(history, web_request, module):
    table = getattr(module, "HIST_TABLE", "job_history")
    before = web_request.get_float("before", -1)
    since = web_request.get_float("since", -1)
    sql = "SELECT COUNT(*) FROM %s WHERE instance_id = ?" % table
    values = ["default"]
    if before != -1:
        sql += " AND end_time < ?"
        values.append(before)
    if since != -1:
        sql += " AND start_time > ?"
        values.append(since)
    cursor = await history.history_table.execute(sql, values)
    row = await cursor.fetchone()
    if row is None:
        return None
    return int(row[0])


async def _handle_list_objs(self, web_request):
    # Stock list_objs duplicated list; the wrapped _handle_jobs_list provides
    # the stock full-window count and the same {count, jobs} shape.
    return await self._handle_jobs_list(web_request)


def patch_history_module(module):
    cls = getattr(module, "History", None)
    if cls is None or getattr(cls, "_phase3m2_patched", False):
        return False
    orig_init = cls.__init__
    orig_list = cls._handle_jobs_list
    orig_component_init = getattr(cls, "component_init", None)
    orig_finish_job = getattr(cls, "finish_job", None)
    orig_reset_totals = getattr(cls, "_handle_job_total_reset", None)

    async def _handle_jobs_list(self, web_request):
        result = await orig_list(self, web_request)
        try:
            count = await _count_history_jobs(self, web_request, module)
            if isinstance(result, dict) and count is not None:
                result["count"] = count
        except Exception:
            logging.exception("phase3m2 history count compatibility failed")
        return result

    def init(self, config):
        orig_init(self, config)
        try:
            request_type = getattr(module, "RequestType", None)
            method = getattr(request_type, "GET", ["GET"])
            self.server.register_endpoint(
                "/server/history/list_objs", method, self._handle_list_objs)
        except Exception:
            logging.exception("phase3m2 list_objs endpoint registration failed")

    async def component_init(self):
        result = await orig_component_init(self)
        _write_from_history(self)
        return result

    async def finish_job(self, status, pstats):
        result = await orig_finish_job(self, status, pstats)
        _write_from_history(self)
        return result

    async def _handle_job_total_reset(self, web_request):
        result = await orig_reset_totals(self, web_request)
        _write_from_history(self)
        return result

    cls.__init__ = init
    cls._handle_jobs_list = _handle_jobs_list
    cls._handle_list_objs = _handle_list_objs
    if orig_component_init is not None:
        cls.component_init = component_init
    if orig_finish_job is not None:
        cls.finish_job = finish_job
    if orig_reset_totals is not None:
        cls._handle_job_total_reset = _handle_job_total_reset
    setattr(cls, "_phase3m2_patched", True)
    return True


async def save_frames_zip(self, webrequest=None):
    """Corrected stock-compatible frame ZIP export (NameError-free)."""
    filelist = sorted(glob.glob(os.path.join(self.temp_dir, "frame*.jpg")))
    self.framecount = len(filelist)
    result = {"action": "saveframes"}
    if not filelist:
        result.update(status="skipped", msg="no frames to save, skip")
        return result
    if self.saveisrunning:
        result.update(status="running", msg="saving frames already")
        return result
    self.saveisrunning = True
    try:
        gcodefilename = "unknown"
        try:
            kresult = await self.klippy_apis.query_objects(
                {"print_stats": None})
            pstats = (kresult or {}).get("print_stats", {}) or {}
            gcodefilename = (pstats.get("filename") or "unknown").split("/")[-1]
        except Exception:
            logging.warning("phase3m2 timelapse filename unavailable")
        now = datetime.now()
        date_time = now.strftime(
            self.config.get("time_format_code", "%Y%m%d_%H%M"))
        outfile = "timelapse_%s_%s" % (gcodefilename, date_time)
        outfileFull = outfile + "_frames.zip"
        os.makedirs(self.out_dir, exist_ok=True)
        out_path = os.path.join(self.out_dir, outfileFull)
        with ZipFile(out_path, "w") as zip_obj:
            for frame in filelist:
                zip_obj.write(frame, os.path.basename(frame))
        logging.info("phase3m2 saved frames: %s", outfileFull)
        result.update(status="finished", zipfile=outfileFull,
                      msg="saved frames")
        return result
    except Exception as exc:
        logging.exception("phase3m2 saveframes failed")
        result.update(status="error",
                      msg="%s: %s" % (type(exc).__name__, exc))
        return result
    finally:
        self.saveisrunning = False


def patch_timelapse_module(module):
    cls = getattr(module, "Timelapse", None)
    if cls is None or getattr(cls, "_phase3m2_patched", False):
        return False
    cls.saveFramesZip = save_frames_zip
    setattr(cls, "_phase3m2_patched", True)
    return True


_TARGETS = {
    "moonraker.components.history": patch_history_module,
    "moonraker.components.timelapse": patch_timelapse_module,
}


def install():
    """Install the narrow import hook; idempotent and failure-isolated."""
    import importlib.abc
    import importlib.util

    for name, fn in list(_TARGETS.items()):
        module = sys.modules.get(name)
        if module is not None:
            try:
                fn(module)
            except Exception:
                logging.exception("phase3m2 patch failed for %s", name)

    class WrappedLoader(importlib.abc.Loader):
        def __init__(self, orig, fullname):
            self.orig = orig
            self.fullname = fullname

        def create_module(self, spec):
            fn = getattr(self.orig, "create_module", None)
            return fn(spec) if fn is not None else None

        def exec_module(self, module):
            self.orig.exec_module(module)
            try:
                fn = _TARGETS.get(self.fullname)
                if fn is not None:
                    fn(module)
            except Exception:
                logging.exception("phase3m2 patch failed for %s", self.fullname)

    class Finder(importlib.abc.MetaPathFinder):
        def __init__(self):
            self._busy = set()

        def find_spec(self, fullname, path=None, target=None):
            if fullname not in _TARGETS or fullname in self._busy:
                return None
            module = sys.modules.get(fullname)
            if module is not None and getattr(
                    getattr(module, "History", None) or
                    getattr(module, "Timelapse", None),
                    "_phase3m2_patched", False):
                return None
            self._busy.add(fullname)
            try:
                spec = importlib.util.find_spec(fullname)
            finally:
                self._busy.discard(fullname)
            if spec is None or spec.loader is None:
                return None
            spec.loader = WrappedLoader(spec.loader, fullname)
            return spec

    if not any(getattr(f, "_phase3m2_finder", False) for f in sys.meta_path):
        finder = Finder()
        finder._phase3m2_finder = True
        sys.meta_path.insert(0, finder)


__all__ = [
    "install", "patch_history_module", "patch_timelapse_module",
    "write_totaltime_mirror", "save_frames_zip",
]
