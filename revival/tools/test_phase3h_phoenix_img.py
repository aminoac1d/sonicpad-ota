"""Offline tests for the Allwinner IMAGEWTY v3 PhoenixSuit repacker."""
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock
import zlib

import phase3h_phoenix_img as img


def make_env(version, size=512):
    body = (b"bootdelay=0\x00swu_version=" + version.encode() +
            b"\x00boot_partition=bootA\x00root_partition=rootfsA\x00\x00")
    data = bytearray(size)
    data[4] = 1
    data[5:5 + len(body)] = body
    struct.pack_into("<I", data, 0, zlib.crc32(data[5:]) & 0xFFFFFFFF)
    return bytes(data)


def build_template(root, version="1.0.6.43.51"):
    env = make_env(version)
    kernel = b"ANDROID!" + b"k" * 4093
    rootfs = b"hsqs" + b"r" * 2996
    uboot = b"sunxi-package" + b"u" * 1088
    boot_resource = b"boot-resource" + b"b" * 1207
    parts = [
        ("sys_config.fex", b"COMMON  ", b"SYS_CONFIG100000", b"sys" * 22),
        ("boot-resource.fex", b"RFSFAT16", b"BOOT-RESOURCE_FE", boot_resource),
        ("Vboot-resource.fex", b"RFSFAT16", b"VBOOT-RESOURCE_F",
         struct.pack("<I", img._vsum_bytes(boot_resource))),
        ("env.fex", b"RFSFAT16", b"ENV_FEX000000000", env),
        ("Venv.fex", b"RFSFAT16", b"VENV_FEX00000000",
         struct.pack("<I", img._vsum_bytes(env))),
        ("env.fex", b"RFSFAT16", b"ENV_FEX000000000", env),
        ("Venv.fex", b"RFSFAT16", b"VENV_FEX00000000",
         struct.pack("<I", img._vsum_bytes(env))),
        ("boot.fex", b"RFSFAT16", b"BOOT_FEX00000000", kernel),
        ("Vboot.fex", b"RFSFAT16", b"VBOOT_FEX0000000",
         struct.pack("<I", img._vsum_bytes(kernel))),
        ("boot.fex", b"RFSFAT16", b"BOOT_FEX00000000", kernel),
        ("Vboot.fex", b"RFSFAT16", b"VBOOT_FEX0000000",
         struct.pack("<I", img._vsum_bytes(kernel))),
        ("rootfs.fex", b"RFSFAT16", b"ROOTFS_FEX000000", rootfs),
        ("Vrootfs.fex", b"RFSFAT16", b"VROOTFS_FEX00000",
         struct.pack("<I", img._vsum_bytes(rootfs))),
        ("rootfs.fex", b"RFSFAT16", b"ROOTFS_FEX000000", rootfs),
        ("Vrootfs.fex", b"RFSFAT16", b"VROOTFS_FEX00000",
         struct.pack("<I", img._vsum_bytes(rootfs))),
        ("boot_package.fex", b"12345678", b"BOOTPKG-00000000", uboot),
    ]
    n = len(parts)
    header = bytearray(0x400)
    header[:8] = b"IMAGEWTY"
    struct.pack_into(
        "<15I", header, 8,
        0x300, 96, 80740352, 1049140, 0, 0, 1024, 0x1234, 0x8743,
        256, 256, 1, 1024, n, 1024)
    data_start = 0x400 + n * 1024
    entries = []
    offsets = []
    off = data_start
    for name, maintype, subtype, payload in parts:
        offsets.append(off)
        stored = img._align_up(len(payload), 16)
        off = img._align_up(off + stored, 1024)
        entries.append((name, maintype, subtype, payload, stored))
    total = img._align_up(off, 4096)
    struct.pack_into("<I", header, 0x18, total)
    path = Path(root) / "template.img"
    with open(path, "wb") as f:
        f.write(header)
        for i, (name, maintype, subtype, payload, stored) in enumerate(entries):
            raw = bytearray(1024)
            struct.pack_into("<II", raw, 0, 256, 1024)
            raw[8:16] = maintype.ljust(8, b"\x00")[:8]
            raw[16:32] = subtype.ljust(16, b"\x00")[:16]
            nameb = name.encode("ascii")
            raw[36:36 + len(nameb)] = nameb
            struct.pack_into("<IIIII", raw, 292, stored, 0, len(payload), 0,
                             offsets[i])
            f.seek(0x400 + i * 1024)
            f.write(raw)
        previous_end = data_start
        for i, (name, _maintype, _subtype, payload, stored) in enumerate(entries):
            if offsets[i] > previous_end:
                f.seek(previous_end)
                f.write(b"\xcd" * (offsets[i] - previous_end))
            f.seek(offsets[i])
            f.write(payload)
            f.write(b"\x00" * (stored - len(payload)))
            previous_end = offsets[i] + stored
        f.seek(previous_end)
        f.write(b"\xcd" * (total - previous_end))
    return path, kernel, rootfs, uboot


class PhoenixImageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.template, self.kernel_data, self.rootfs_data, self.uboot_data = \
            build_template(self.root)
        self.kernel = self.root / "kernel"
        self.rootfs = self.root / "rootfs.sqsh"
        self.uboot = self.root / "uboot"
        self.kernel.write_bytes(self.kernel_data)
        self.rootfs.write_bytes(self.rootfs_data)
        self.uboot.write_bytes(self.uboot_data)
        self.out = self.root / "out" / "rc6.img"

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, version="1.0.6.54.26", **kw):
        return img.build_image(
            self.template, self.kernel, self.uboot, self.rootfs, self.out,
            version, enforce_pins=False, **kw)

    def test_build_roundtrip_and_manifest(self):
        manifest_path = self.root / "img-manifest.json"
        manifest = img.build_image(
            self.template, self.kernel, self.uboot, self.rootfs, self.out,
            "1.0.6.54.26", manifest_path=manifest_path, enforce_pins=False)
        self.assertEqual(manifest["schema"], "sonicpad-phase3h-phoenix-img/1")
        self.assertEqual(manifest["image"]["sha256"],
                         hashlib.sha256(self.out.read_bytes()).hexdigest())
        self.assertEqual(json.loads(manifest_path.read_text("utf-8")),
                         manifest)
        info = img.read_image(self.out)
        layout = img.verify_layout(info)
        self.assertEqual(layout["v_checksums_valid"], 7)
        self.assertEqual(layout["env_crc_valid"], 2)
        validation = manifest["validation"]
        self.assertEqual(validation["changed_counts"]["rootfs.fex"], 2)
        self.assertEqual(validation["changed_counts"]["boot_package.fex"], 1)
        self.assertGreaterEqual(validation["immutable_segments_verified"], 2)
        self.assertTrue(validation["rootfs_fits_partition"])
        self.assertEqual(info.entries[0].offset, info.data_start)
        for e in info.entries:
            self.assertEqual(e.offset % 1024, 0)
            self.assertEqual(e.stored, img._align_up(e.original, 16))
        for env_entry in info.by_name("env.fex"):
            with open(self.out, "rb") as f:
                f.seek(env_entry.offset)
                env = f.read(env_entry.original)
            self.assertEqual(env[4], 1)
            self.assertIn(b"swu_version=1.0.6.54.26", env)
            self.assertNotIn(b"swu_version=1.0.6.43.51", env)
        for boot_entry in info.by_name("boot.fex"):
            self.assertEqual(img._entry_sha256(self.out, boot_entry),
                             hashlib.sha256(self.kernel_data).hexdigest())
        for rootfs_entry in info.by_name("rootfs.fex"):
            self.assertEqual(img._entry_sha256(self.out, rootfs_entry),
                             hashlib.sha256(self.rootfs_data).hexdigest())

    def test_immutable_sysconfig_bytes_stay_identical(self):
        self.build()
        tpl = img.read_image(self.template)
        out = img.read_image(self.out)
        a, b = tpl.by_name("sys_config.fex")[0], out.by_name("sys_config.fex")[0]
        with open(self.template, "rb") as f:
            f.seek(a.offset)
            old = f.read(a.original)
        with open(self.out, "rb") as f:
            f.seek(b.offset)
            new = f.read(b.original)
        self.assertEqual(old, new)

    def test_existing_output_requires_force(self):
        self.build()
        with self.assertRaises(ValueError):
            self.build()
        second = self.build(force=True)
        self.assertEqual(second["version"], "1.0.6.54.26")

    def test_validator_rejects_tampered_payload(self):
        self.build()
        out = img.read_image(self.out)
        e = out.by_name("boot.fex")[0]
        with open(self.out, "r+b") as f:
            f.seek(e.offset + 10)
            old = f.read(1)
            f.seek(e.offset + 10)
            f.write(bytes([old[0] ^ 0xFF]))
        with self.assertRaises(ValueError) as ctx:
            img.verify_layout(img.read_image(self.out))
        self.assertIn("V checksum", str(ctx.exception))

    def test_validator_rejects_env_crc_tamper(self):
        self.build()
        out = img.read_image(self.out)
        e = out.by_name("env.fex")[0]
        with open(self.out, "r+b") as f:
            f.seek(e.offset + 40)
            old = f.read(1)
            f.seek(e.offset + 40)
            f.write(bytes([old[0] ^ 0x01]))
        with self.assertRaises(ValueError) as ctx:
            img.verify_layout(img.read_image(self.out))
        self.assertIn("env CRC", str(ctx.exception))

    def test_validator_rejects_bad_gap_fill(self):
        self.build()
        tpl = img.read_image(self.template)
        first, second = tpl.entries[0], tpl.entries[1]
        out = img.read_image(self.out)
        gap_start = out.entries[0].offset + out.entries[0].stored
        with open(self.out, "r+b") as f:
            f.seek(gap_start)
            f.write(b"\x00")
        with self.assertRaises(ValueError) as ctx:
            img.verify_layout(img.read_image(self.out))
        self.assertIn("0xCD", str(ctx.exception))

    def test_rootfs_partition_limit_is_enforced(self):
        with mock.patch.object(img, "ROOTFS_PARTITION_BYTES", 100):
            with self.assertRaises(ValueError) as ctx:
                img._validate_inputs(
                    self.template.resolve(), self.kernel.resolve(),
                    self.uboot.resolve(), self.rootfs.resolve(), False)
        self.assertIn("partition limit", str(ctx.exception))

    def test_longer_then_old_version_rewrites_env_safely(self):
        self.build(version="1.0.6.54.260")
        first = self.build(version="1.0.6.54.26", force=True)
        self.assertEqual(first["version"], "1.0.6.54.26")
        out = img.read_image(self.out)
        for env_entry in out.by_name("env.fex"):
            with open(self.out, "rb") as f:
                f.seek(env_entry.offset)
                env = f.read(env_entry.original)
            self.assertIn(b"swu_version=1.0.6.54.26", env)
            self.assertEqual(env[-2:], b"\x00\x00")

    def test_reject_non_squashfs_rootfs(self):
        self.rootfs.write_bytes(b"not-a-squashfs")
        with self.assertRaises(ValueError) as ctx:
            self.build()
        self.assertIn("SquashFS", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
