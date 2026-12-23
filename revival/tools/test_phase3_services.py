"""Use real builder/proxy code, substitute Klippy and Moonraker processes."""
import json
from contextlib import nullcontext
from pathlib import Path
import shutil
import socket
import sys
import unittest
from unittest.mock import patch

import phase3_services as service
import phase3_release as release
import test_phase3_release as fixtures

KLIPPY = """
import socket, sys, time
from pathlib import Path
uds = socket.socket(socket.AF_UNIX)
uds.bind(sys.argv[sys.argv.index('-a')+1])
uds.listen()
time.sleep(30)
"""

MOON = """
import configparser, sys, json
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
cfg = Path(sys.argv[sys.argv.index('-c')+1])
conf = configparser.ConfigParser()
conf.read(cfg)
assert 'config_path' not in conf['file_manager']
assert 'log_path' not in conf['file_manager']
printer = cfg.with_name('printer.cfg')
conf.read(printer)
assert not conf['mcu']['serial'].startswith('/dev/')
assert Path(conf['virtual_sdcard']['path']).is_dir()
results = {'/server/info': dict(klippy_connected=True, klippy_state='ready'),
           '/printer/info': dict(state='ready', config_file=str(printer)),
           '/printer/objects/list':dict(objects=conf.sections())}
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(dict(result=results[self.path])).encode())
HTTPServer((conf['server']['host'], int(conf['server']['port'])), Handler).serve_forever()
"""


class Integration(unittest.TestCase):
    def setUp(self):
        case = fixtures.Tests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.addCleanup(case.tearDown)
        self.root = case.root.resolve()
        case.stage('old')
        release.trial(self.root, 'old', lambda p: True)
        self.rt = case.stage('new').resolve()
        (self.rt / release.RUNTIME[0]).write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        self.emulate_socket = False
        try:
            with socket.socket(socket.AF_UNIX):
                pass
        except PermissionError:
            self.emulate_socket = True
        klippy = KLIPPY
        if self.emulate_socket:
            klippy = KLIPPY.split("uds =")[0] + "Path(sys.argv[sys.argv.index('-a')+1]).touch()\ntime.sleep(30)"
        (self.rt / release.RUNTIME[1]).write_text(klippy)
        (self.rt / release.RUNTIME[2]).write_text(MOON)
        for p in release.BUILDER:
            if p.startswith("bin/"):
                continue
            src = release.REPO / "mcu_builder" / p
            self.assertEqual(release.lc.sha256_file(src), release.pins()["builder"][p])
            shutil.copyfile(src, self.rt / release.location(p))
        (self.rt / release.RUNTIME[-1]).write_text("# simulated guard")
        self.procs = []
        self.original = service.subprocess.Popen

    def execute(self, timeout=6):
        manifest = self.rt / '.phase3.json'
        data = json.loads(manifest.read_text())
        # The fixture substitutes runtime files after staging; refresh the
        # complete RC3 manifest (tracked + untracked + links + directories).
        data.update(release.make_manifest('new', data['pins'], self.rt))
        release.write_json(manifest, data)

        def spawn(*args, **kwargs):
            proc = self.original(*args, **kwargs)
            self.procs.append(proc)
            return proc

        marker = patch.object(Path, "is_socket", Path.is_file) if self.emulate_socket else nullcontext()
        with patch.object(service.subprocess, "Popen", spawn), marker:
            release.trial(self.root, 'new', lambda p: service.smoke(p, timeout, .07))

    def tearDown(self):
        self.assertTrue(all(p.poll() is not None for p in self.procs))
        self.assertFalse((self.root / '.phase3-pending').exists())

    def test_services_together(self):
        self.execute()
        self.assertEqual(len(self.procs), 4)
        self.assertEqual(release.link_value(self.root, 'current'), 'new')

    def test_wrong_config(self):
        (self.rt / release.RUNTIME[2]).write_text(MOON.replace('str(printer)', "'stock.cfg'"))
        with self.assertRaises(TimeoutError):
            self.execute(1.5)
        self.assertEqual(release.link_value(self.root, 'current'), 'old')

    def test_missing_module(self):
        (self.rt / release.RUNTIME[2]).write_text(MOON.replace('objects=conf.sections()', 'objects=[]'))
        with self.assertRaises(TimeoutError):
            self.execute(1.5)
        self.assertEqual(release.link_value(self.root, 'current'), 'old')

    def test_wrong_builder_identity(self):
        src = self.rt / "builder/mcu_builder/source.json"
        src.write_text(json.dumps({"commit": "unexpected"}))
        with self.assertRaises(TimeoutError):
            self.execute(1.5)
        self.assertEqual(release.link_value(self.root, 'current'), 'old')

    def test_early_exit(self):
        (self.rt / release.RUNTIME[1]).write_text('raise SystemExit(4)')
        with self.assertRaisesRegex(RuntimeError, 'klippy exited 4'):
            self.execute()
        self.assertEqual(release.link_value(self.root, 'current'), 'old')

    def test_unrelated_listener(self):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            sock.listen()
            p = self.original([sys.executable, '-c', 'import time; time.sleep(10)'])
            self.addCleanup(service.stop, p)
            with self.assertRaises(ConnectionError):
                service.get(p, sock.getsockname()[1], '/server/info')


if __name__ == '__main__':
    unittest.main()
