"""Linux offline tests with tiny substitute archives. No device or network."""
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import phase3_release as rel


FILE_MANAGER_STUB = '''class FileManager:
    def register_data_folder(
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

    def register_directory(self, root, path, full_access=False):
        if path is None:
            return False
        path = os.path.abspath(os.path.expanduser(path))
'''


def bundle(path, names, contents=None):
    contents = contents or {}
    with tarfile.open(path, 'w:gz') as f:
        for name in names:
            data = contents.get(name, b'x')
            info = tarfile.TarInfo(name)
            info.mode = 0o755
            info.size = len(data)
            f.addfile(info, io.BytesIO(data))
    return rel.lc.sha256_file(path)


class Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root = base / 'lab'
        self.cfg = self.root / 'config/printer.cfg'
        self.cfg.parent.mkdir(parents=True)
        self.cfg.write_text('preserve')
        self.rt = base / 'rt.tar.gz'
        self.b = base / 'builder'
        for p in rel.BUILDER + (rel.SOURCE,):
            (self.b / p).parent.mkdir(exist_ok=True, parents=True)
            (self.b / p).write_bytes(b'x')
        contents = {
            'sonicpad-runtime/' + rel.PATCHED_RUNTIME[0]:
                b'headers = [\n' + rel.CORS_OLD.encode() + b']\n',
            'sonicpad-runtime/' + rel.PATCHED_RUNTIME[1]:
                FILE_MANAGER_STUB.encode(),
        }
        self.expected = {'commit': 'demo', 'python': rel.lc.sha256_file(self.b / 'core.py'),
                         'runtime_sha256': bundle(
                             self.rt,
                             ['sonicpad-runtime/' + p for p in rel.RUNTIME + rel.PATCHED_RUNTIME],
                             contents)}
        self.source(['lib/kconfiglib/kconfiglib.py', 'lib/stm32f4/test.h'])

    def source(self, libs):
        digest = bundle(self.b / rel.SOURCE, ['src/' + n for n in ['Makefile','klippy/klippy.py'] + libs])
        self.expected['source_sha256'] = digest
        (self.b / 'source.json').write_text(json.dumps(dict(commit='demo', archive=rel.SOURCE,
                                                            archive_sha256=digest)))
        self.expected['builder'] = {p: rel.lc.sha256_file(self.b / p) for p in rel.BUILDER}

    def tearDown(self):
        self.assertEqual(self.cfg.read_text(), 'preserve')

    def stage(self, version='A'):
        return rel.stage(self.root, version, self.rt, self.b, self.expected)

    def active(self):
        return rel.link_value(self.root, 'current')

    def test_published_pins(self):
        self.assertEqual(len(rel.pins()['builder']), len(rel.BUILDER))

    def test_switch_and_restore(self):
        for v in 'ABC':
            self.stage(v)
        for v in 'AB':
            rel.trial(self.root, v, lambda p: p == (self.root/'current').resolve())
        with self.assertRaises(ValueError):
            rel.trial(self.root, 'C', lambda p: False)
        self.assertEqual(self.active(), 'B')
        self.assertEqual(rel.link_value(self.root, 'previous'), 'A')

    def test_first_boot_failure(self):
        self.stage()
        with self.assertRaises(ZeroDivisionError):
            rel.trial(self.root, 'A', lambda p: 1/0)
        self.assertIsNone(self.active())

    def test_process_loss(self):
        self.stage()
        self.stage('B')
        rel.trial(self.root, 'A', lambda p: True)
        pid = os.fork()
        if pid == 0:
            try:
                rel.trial(self.root, 'B', lambda p: os._exit(37))
            finally:
                os._exit(1)
        self.assertEqual(os.waitpid(pid, 0)[1], 37 << 8)
        self.assertEqual(self.active(), 'B')
        with self.assertRaisesRegex(ValueError, 'recovery first'):
            rel.trial(self.root, 'A', lambda p: True)
        self.assertTrue(rel.recover(self.root))
        self.assertEqual(self.active(), 'A')
        self.assertFalse(rel.recover(self.root))

    def test_native_layout(self):
        path = self.stage()
        self.assertTrue((path / 'builder/mcu_builder' / rel.SOURCE).is_file())
        cpp = path / 'builder/bin/cpp'
        self.assertIn('arm-none-eabi-cpp "$@"', cpp.read_text())
        self.assertTrue(all(os.access(path / p, os.X_OK) for p in rel.EXEC))
        cpp.chmod(0o644)
        with self.assertRaisesRegex(ValueError, 'not executable'):
            rel.trial(self.root, 'A', lambda p: True)

    def test_missing_lib(self):
        self.source([])
        with self.assertRaisesRegex(ValueError, 'incomplete MCU'):
            self.stage()

    def test_bad_runtime(self):
        self.rt.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'wrong runtime'):
            self.stage()

    def test_wrong_builder(self):
        (self.b/'core.py').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'builder pin'):
            self.stage()

    def test_modified_candidate(self):
        (self.stage()/'builder/mcu_builder/core.py').write_text('modified')
        with self.assertRaisesRegex(ValueError, 'changed file'):
            rel.trial(self.root, 'A', lambda p: True)
        self.assertIsNone(self.active())

    def test_space(self):
        with patch.object(rel.shutil, 'disk_usage') as disk:
            disk.return_value.free = 1
            with self.assertRaisesRegex(ValueError, 'insufficient space'):
                self.stage()
        self.assertEqual(list((self.root/'releases').iterdir()), [])

    def test_exclusive(self):
        with rel.locked(self.root):
            with self.assertRaises(BlockingIOError):
                self.stage()

    def test_duplicate(self):
        self.stage()
        with self.assertRaisesRegex(ValueError, 'exists'):
            self.stage()

    def test_bad_paths(self):
        for v in ('.','..','../config','/tmp'):
            with self.assertRaises(ValueError):
                self.stage(v)
        (self.root/'releases').symlink_to(self.cfg.parent)
        with self.assertRaises(ValueError):
            self.stage()

    def test_tar_escape(self):
        self.expected['runtime_sha256'] = bundle(self.rt, ['../../../../config/printer.cfg'])
        with self.assertRaises(ValueError):
            self.stage()

    def test_version_and_cors_metadata(self):
        path = self.stage()
        self.assertEqual((path / 'klipper/klippy/.version').read_text().strip(),
                         rel.VERSION_FILES['klipper/klippy/.version'])
        self.assertEqual((path / 'moonraker/moonraker/.version').read_text().strip(),
                         rel.VERSION_FILES['moonraker/moonraker/.version'])
        text = (path / rel.PATCHED_RUNTIME[0]).read_text()
        self.assertIn(rel.CORS_NEW, text)
        self.assertNotIn(rel.CORS_OLD, text)
        fm = (path / rel.PATCHED_RUNTIME[1]).read_text()
        self.assertIn("def _sonicpad_path", fm)
        self.assertIn("sonic_fixed = self._sonicpad_path(root)", fm)
        self.assertIn("/mnt/UDISK/.crealityprint/upload", fm)
        self.assertTrue((path / "moonraker/moonraker/components/timelapse.py").is_file())


if __name__ == '__main__':
    unittest.main()
