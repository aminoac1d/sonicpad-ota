"""Static RC3 tests for builder access control and data-directory modes."""
import re
import shutil
import subprocess
from pathlib import Path
import tempfile
import unittest

import phase3_rootfs as rootfs

HERE = Path(__file__).resolve().parent
BOOT = HERE / "phase3_assets/usr/lib/sonicpad/runtime_boot.sh"
BUILDER_ROUTES = (
    "/api/feedback/update_klipper_bin",
    "/settings/printer/bin",
)


def location_blocks(text, pattern):
    """Return brace-balanced location blocks whose opening line matches."""
    lines = text.splitlines(keepends=True)
    blocks = []
    start = None
    depth = 0
    for line in lines:
        if start is None:
            if re.match(pattern, line):
                start = line
                depth = line.count("{") - line.count("}")
                if depth == 0:
                    blocks.append(start)
                    start = None
            continue
        start += line
        depth += line.count("{") - line.count("}")
        if depth == 0:
            blocks.append(start)
            start = None
    return blocks


class RuntimeBootPermissions(unittest.TestCase):
    def setUp(self):
        self.text = BOOT.read_text(encoding="utf-8")

    def test_no_world_writable_modes_are_created(self):
        self.assertNotRegex(self.text, r"chmod\s+0?777\b")
        self.assertNotIn("chmod -R", self.text)
        modes = re.findall(r"chmod\s+([0-7]{3,4})\s", self.text)
        self.assertIn("0755", modes)
        for mode in modes:
            self.assertEqual(int(mode, 8) & 0o002, 0,
                             "world-writable chmod mode: " + mode)

    def test_runtime_umask_and_existing_stock_dirs_are_tightened(self):
        self.assertIn("umask 022", self.text)
        self.assertIn('secure_dir "$UDISK/$d"', self.text)
        self.assertIn('secure_dir "$UDISK/.crealityprint/$d"', self.text)
        self.assertIn('secure_dir "$UDISK/.sonicpad_moonraker/$d/database"', self.text)
        self.assertIn('[ ! -L "$secure_target" ]', self.text)
        # The inherited 1777 mount point itself is deliberately not changed.
        self.assertNotIn('secure_dir "$UDISK"', self.text)
        self.assertNotIn('chmod 0755 "$UDISK"', self.text)

    def test_shell_syntax(self):
        sh = shutil.which("sh")
        if not sh:
            self.skipTest("POSIX shell not available")
        proc = subprocess.run([sh, "-n", str(BOOT)], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
        self.assertEqual(proc.returncode, 0, proc.stdout.decode("utf-8", "replace"))


class BuilderAccessControl(unittest.TestCase):
    def test_builder_location_template_is_loopback_only(self):
        for route in BUILDER_ROUTES:
            blocks = location_blocks(rootfs.BUILDER_LOCATIONS,
                                     r"^\s*location \^~ " + re.escape(route) + r"\s*\{")
            self.assertEqual(len(blocks), 1, route)
            block = blocks[0]
            self.assertIn("allow 127.0.0.1;", block)
            self.assertIn("allow ::1;", block)
            self.assertIn("deny all;", block)
            self.assertIn("client_max_body_size 256k;", block)
            self.assertIn("proxy_pass http://127.0.0.1:8070;", block)
            # Keep the original methods; the UI uses both POST and GET polling.
            self.assertNotIn("limit_except", block)
            self.assertNotIn("$request_method", block)

    def test_patched_nginx_applies_acl_only_to_builder_routes(self):
        config = (
            "events {}\n"
            "http {\n"
            "    server {\n"
            "        listen 80;\n"
            "        location /settings {\n"
            "            proxy_pass http://127.0.0.1:8004;\n"
            "        }\n"
            "        location /files {\n"
            "            proxy_pass http://127.0.0.1:8004;\n"
            "        }\n"
            "    }\n"
            "    server {\n"
            "        listen 8000;\n"
            "        location /settings {\n"
            "            proxy_pass http://127.0.0.1:8004;\n"
            "        }\n"
            "        location /files {\n"
            "            proxy_pass http://127.0.0.1:8004;\n"
            "        }\n"
            "    }\n"
            "    server {\n"
            "        listen 8819;\n"
            "        location /files {\n"
            "            proxy_pass http://127.0.0.1:8004;\n"
            "        }\n"
            "    }\n"
            "}\n"
        )
        with tempfile.TemporaryDirectory() as temp:
            tree = Path(temp)
            target = tree / "etc/nginx/nginx.conf"
            target.parent.mkdir(parents=True)
            target.write_text(config, encoding="utf-8")
            rootfs.patch_nginx(tree)
            patched = target.read_text(encoding="utf-8")
        for route in BUILDER_ROUTES:
            blocks = location_blocks(patched,
                                     r"^\s*location \^~ " + re.escape(route) + r"\s*\{")
            self.assertEqual(len(blocks), 2, route)
            for block in blocks:
                self.assertIn("allow 127.0.0.1;", block)
                self.assertIn("allow ::1;", block)
                self.assertIn("deny all;", block)
                self.assertIn("client_max_body_size 256k;", block)
                self.assertIn("proxy_pass http://127.0.0.1:8070;", block)
        settings = location_blocks(patched, r"^\s*location /settings\s*\{\s*$")
        self.assertEqual(len(settings), 2)
        for block in settings:
            self.assertIn("proxy_pass http://127.0.0.1:8005;", block)
            self.assertNotIn("allow 127.0.0.1;", block)
            self.assertNotIn("deny all;", block)
            self.assertNotIn("client_max_body_size", block)
        files = location_blocks(patched, r"^\s*location /files\s*\{\s*$")
        self.assertEqual(len(files), 3)
        for block in files:
            self.assertIn("proxy_pass http://127.0.0.1:8005;", block)


if __name__ == "__main__":
    unittest.main()
