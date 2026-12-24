"""Versioned offline Klipper MCU build core for SonicPad.

One build creates a fresh unique workspace, extracts the pinned Klipper source,
runs Klipper's own Kconfig and Makefile through ``make``, validates both the
effective configuration and the resulting ELF/binary, and publishes artifacts
atomically only after every check succeeds.
"""
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import uuid

from . import elfcheck
from .constants import PINNED_SOURCE_VERSION, PINNED_SOURCE_COMMIT, PINNED_SOURCE_SHA256
from .eligibility import evaluate_eligibility
from .profiles import profile_by_mcu, PROFILES


class BuildError(Exception):
    def __init__(self, message, log_tail=None):
        super().__init__(message)
        self.log_tail = log_tail or ""


class ValidationError(BuildError):
    pass


class DependencyError(BuildError):
    pass


class BuildCancelled(BuildError):
    pass


class BuildTimeout(BuildError):
    pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_kconfig(text):
    """Parse a Klipper .config into active and unset maps."""
    if not isinstance(text, str):
        raise ValidationError("config_text must be a string")
    if len(text.encode("utf-8")) > 1024 * 1024:
        raise ValidationError("config_text too large")
    if "\x00" in text:
        raise ValidationError("config_text contains NUL")
    active = {}
    unset = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            if line.startswith("# CONFIG_") and line.endswith(" is not set"):
                key = line[2:-len(" is not set")].strip()
                unset.add(key)
            continue
        if "=" not in line:
            raise ValidationError("invalid config line: %r" % raw[:120])
        key, value = line.split("=", 1)
        if not key.startswith("CONFIG_") or not key[7:].replace("_", "").replace("0", "").replace("1", "").replace("2", "").replace("3", "").replace("4", "").replace("5", "").replace("6", "").replace("7", "").replace("8", "").replace("9", "").isalnum():
            raise ValidationError("invalid config key: %r" % key[:120])
        active[key] = value
    return active, unset


def _norm(v):
    if v is None:
        return None
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        return v[1:-1]
    return v


def _int(v, default=None):
    if v is None:
        return default
    try:
        return int(v, 0)
    except ValueError:
        return default


def _which(name, env):
    for d in env.get("PATH", "").split(os.pathsep):
        p = os.path.join(d, name)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


class Builder(object):
    def __init__(self, config):
        self.config = dict(config)
        self.source_archive = os.path.abspath(self.config["source_archive"])
        self.source_sha256 = self.config.get("source_sha256", PINNED_SOURCE_SHA256)
        self.workspace_root = os.path.abspath(self.config["workspace_root"])
        self.output_root = os.path.abspath(self.config["output_root"])
        self.export_root = os.path.abspath(self.config.get("export_root", "/mnt/exUDISK"))
        self.logs_root = os.path.abspath(self.config.get("logs_root", os.path.join(self.workspace_root, "logs")))
        self.toolchain_paths = list(self.config.get("toolchain_paths", []))
        base_path = self.config.get("path") or os.environ.get("PATH", "")
        self.env = os.environ.copy()
        self.env["PATH"] = os.pathsep.join(self.toolchain_paths + [base_path])
        self.env["LC_ALL"] = "C"
        self.env["LANG"] = "C"
        self.jobs = int(self.config.get("jobs", 6))
        self.timeout_seconds = float(self.config.get("timeout_seconds", 600))
        self.min_free_bytes = int(self.config.get("min_free_bytes", 512 * 1024 * 1024))
        self.version_value = self.config.get("version", "v0.14.0+c9559fa")
        self.preserve_workspace = bool(self.config.get("preserve_workspace", False))
        self._cancel = threading.Event()
        self._proc = None
        self._proc_lock = threading.Lock()

    # ----- preflight / environment -----
    def preflight(self):
        if not os.path.isfile(self.source_archive):
            raise DependencyError("pinned Klipper source archive is missing")
        actual = sha256_file(self.source_archive)
        if actual != self.source_sha256:
            raise DependencyError("Klipper source archive SHA-256 mismatch")
        for tool in ("make", "python3", "cpp"):
            path = _which(tool, self.env)
            if not path:
                raise DependencyError("required build dependency missing: %s" % tool)
        if not self.version_value:
            raise DependencyError("build version metadata is empty")
        return True

    def _check_profile_tools(self, profile):
        tools = {
            "arm": ("arm-none-eabi-gcc", "arm-none-eabi-objcopy", "arm-none-eabi-objdump"),
            "avr": ("avr-gcc",),
        }.get(profile.get("machine"), ())
        for tool in tools:
            if not _which(tool, self.env):
                raise DependencyError("toolchain for %s missing: %s" % (profile.get("family"), tool))

    def _check_disk(self):
        probe = self.workspace_root
        while not os.path.exists(probe):
            parent = os.path.dirname(probe)
            if parent == probe:
                break
            probe = parent
        free = shutil.disk_usage(probe).free
        if free < self.min_free_bytes:
            raise DependencyError("insufficient free space: %d bytes available, need %d" %
                                  (free, self.min_free_bytes))

    def _extract_pinned_source(self, dest):
        """Extract the archive with Python (no GNU-tar dependency).

        Target devices only carry BusyBox tar, whose --strip-components option
        is absent. Python's tarfile is available in both the private Python
        3.12 runtime and the builder image. The archive's single top-level
        directory is stripped and every member path is checked for traversal.
        """
        with tarfile.open(self.source_archive, "r:gz") as tf:
            for member in tf.getmembers():
                raw = member.name.replace("\\", "/")
                parts = [p for p in raw.split("/") if p not in ("", ".")]
                if raw.startswith("/") or any(p == ".." for p in parts):
                    raise BuildError("unsafe path in Klipper source archive")
                if member.issym() or member.islnk():
                    link = member.linkname.replace("\\", "/")
                    lparts = [p for p in link.split("/") if p not in ("", ".")]
                    if link.startswith("/") or any(p == ".." for p in lparts):
                        raise BuildError("unsafe link in Klipper source archive")
                    member.linkname = "/".join(lparts[1:])
                parts = parts[1:]
                if not parts:
                    continue
                member.name = "/".join(parts)
                try:
                    tf.extract(member, dest, filter="data")
                except TypeError:
                    tf.extract(member, dest)

    def _set_cancel(self):
        self._cancel.set()
        with self._proc_lock:
            p = self._proc
        if p is not None and p.poll() is None:
            try:
                os.killpg(os.getpgid(p.pid), signal.SIGTERM)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass

    def cancel(self):
        self._set_cancel()

    def _run(self, args, cwd, log, timeout=None):
        log.write("+ " + " ".join(args) + "\n")
        log.flush()
        start = time.time()
        p = subprocess.Popen(args, cwd=cwd, env=self.env, stdout=log,
                             stderr=subprocess.STDOUT, text=True,
                             start_new_session=True)
        with self._proc_lock:
            self._proc = p
        try:
            while True:
                rc = p.poll()
                if rc is not None:
                    return rc
                if self._cancel.is_set():
                    try:
                        os.killpg(os.getpgid(p.pid), signal.SIGTERM)
                    except Exception:
                        p.kill()
                    try:
                        p.wait(timeout=10)
                    except Exception:
                        try:
                            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
                        except Exception:
                            pass
                    raise BuildCancelled("build cancelled")
                if time.time() - start > (timeout or self.timeout_seconds):
                    try:
                        os.killpg(os.getpgid(p.pid), signal.SIGTERM)
                    except Exception:
                        p.kill()
                    try:
                        p.wait(timeout=10)
                    except Exception:
                        try:
                            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
                        except Exception:
                            pass
                    raise BuildTimeout("build timed out")
                time.sleep(0.25)
        finally:
            with self._proc_lock:
                self._proc = None

    @staticmethod
    def _tail(log_path, n=4000):
        try:
            with open(log_path, "r", errors="replace") as f:
                data = f.read()
            return data[-n:]
        except Exception:
            return ""

    def _validate_effective(self, requested, effective, profile):
        # The requested active values must survive Kconfig resolution, except
        # hidden clock-reference symbols which Kconfig omits from .config when
        # LOW_LEVEL_OPTIONS is off; those are checked below by frequency.
        for k, v in requested.items():
            if k.startswith("CONFIG_STM32_CLOCK_REF_") and k not in effective:
                continue
            if k.startswith("CONFIG_AVR_FREQ_") and k not in effective:
                continue
            if (k.startswith("CONFIG_AVR_SERIAL_") or k == "CONFIG_AVR_USB") and k not in effective:
                continue
            if profile.get("family") == "AVR" and k == "CONFIG_CANBUS_FREQUENCY":
                # Kconfig v0.14 normalizes this default for AVR without CAN;
                # the effective value is still parsed and recorded.
                continue
            if profile.get("family") == "AVR" and (
                    k == "CONFIG_USB" or k.startswith("CONFIG_HAVE_") or
                    k == "CONFIG_INLINE_STEPPER_HACK"):
                # The original client-side AVR generator emits a few legacy or
                # derived symbols (USB ids/HAVE_* helpers) that Klipper v0.14
                # Kconfig drops for non-USB AVR models. The real interface is
                # determined from CONFIG_AVR_SERIAL_* / CONFIG_AVR_USB below.
                continue
            if k not in effective and (
                    k.startswith("CONFIG_HAVE_") or
                    k in ("CONFIG_INLINE_STEPPER_HACK", "CONFIG_USB")):
                # Legacy/derived symbols emitted by the original Qt and browser
                # config generators. Real target fields are still validated
                # from the effective Kconfig below.
                continue
            if k not in effective:
                raise ValidationError("requested config key was dropped by Kconfig: %s" % k)
            if _norm(effective[k]) != _norm(v):
                raise ValidationError("requested config changed by Kconfig: %s (%r -> %r)" %
                                      (k, _norm(v), _norm(effective[k])))
        if effective.get("CONFIG_MCU") and _norm(effective["CONFIG_MCU"]) != profile["mcu"]:
            raise ValidationError("effective MCU does not match profile")
        for sym in (profile.get("arch_symbol"), profile.get("model_symbol")):
            if sym and effective.get(sym) != "y":
                raise ValidationError("effective config lacks %s" % sym)

        family = profile.get("family")
        if family in ("AVR", "ATSAM"):
            boot_label, boot_spec, offset = "No bootloader", {"symbol": None, "offset": 0}, 0
        else:
            # Some UI bootloader labels are aliases of the same Kconfig symbol
            # (for example "8KiB bootloader" and "8KiB bootloader (stm32duino)").
            # Count active symbols, not labels.
            active_boots = {}
            for label, spec in profile["bootloaders"].items():
                if spec.get("symbol") and effective.get(spec["symbol"]) == "y":
                    active_boots.setdefault(spec["symbol"], (label, spec))
            boots = list(active_boots.values())
            if len(boots) != 1:
                raise ValidationError("expected exactly one bootloader selection, got %d" % len(boots))
            boot_label, boot_spec = boots[0]
            offset = boot_spec["offset"]

        intfs = [(label, spec) for label, spec in profile["interfaces"].items()
                 if spec.get("symbol") and effective.get(spec["symbol"]) == "y"]
        if len(intfs) > 1:
            raise ValidationError("multiple communication interfaces active")
        if len(intfs) == 0 and family == "AVR":
            # The AVR interface choice is hidden when LOW_LEVEL_OPTIONS is
            # off; infer the Kconfig default from SERIAL_PORT/USBSERIAL.
            if effective.get("CONFIG_USBSERIAL") == "y":
                if_label, if_spec = "USB", profile["interfaces"]["USB"]
            else:
                port = _int(effective.get("CONFIG_SERIAL_PORT"), 0)
                label = "SERIAL_UART%d" % port
                if label not in profile["interfaces"]:
                    raise ValidationError("could not determine AVR communication interface")
                if_label, if_spec = label, profile["interfaces"][label]
        elif len(intfs) == 1:
            if_label, if_spec = intfs[0]
        else:
            raise ValidationError("expected exactly one communication interface, got %d" % len(intfs))
        kind = if_spec["kind"]
        baud = None
        if kind == "serial":
            baud = _int(effective.get("CONFIG_SERIAL_BAUD"), 250000)
            if baud < 1200 or baud > 4000000:
                raise ValidationError("invalid serial baud: %r" % effective.get("CONFIG_SERIAL_BAUD"))
            if "CONFIG_SERIAL_BAUD" in requested and _int(requested["CONFIG_SERIAL_BAUD"], None) != baud:
                raise ValidationError("serial baud was not honored")
        if kind == "can":
            if _int(effective.get("CONFIG_CANBUS_FREQUENCY"), None) is None:
                raise ValidationError("CAN build lacks CONFIG_CANBUS_FREQUENCY")

        clocks = [(label, spec) for label, spec in profile["clocks"].items()
                  if spec.get("symbol") and effective.get(spec["symbol"]) == "y"]
        if len(clocks) > 1:
            raise ValidationError("multiple clock references active")
        if len(clocks) == 1:
            clock_label, clock_spec = clocks[0]
        else:
            # With LOW_LEVEL_OPTIONS off the clock-reference choice is hidden
            # and Kconfig may omit the symbol while retaining the default.
            if family == "AVR":
                freq = _int(effective.get("CONFIG_CLOCK_FREQ"), 16000000)
                matches = [label for label, spec in profile["clocks"].items()
                           if spec.get("hz") == freq]
                if not matches:
                    raise ValidationError("could not determine effective AVR clock frequency")
                clock_label = matches[0]
                clock_spec = profile["clocks"][clock_label]
            elif family in ("LPC176x", "RP2040", "ATSAM"):
                # These families have a fixed clock with no Kconfig choice.
                clock_label, clock_spec = next(iter(profile["clocks"].items()))
            else:
                freq = _int(effective.get("CONFIG_CLOCK_REF_FREQ"), 8000000)
                by_freq = {"8 MHz crystal": 8000000, "12 MHz crystal": 12000000,
                           "16 MHz crystal": 16000000, "25 MHz crystal": 25000000,
                           "Internal clock": 1}
                matches = [label for label in profile["clocks"] if by_freq.get(label) == freq]
                if not matches:
                    raise ValidationError("could not determine effective clock reference")
                clock_label = matches[0]
                clock_spec = profile["clocks"][clock_label]
        requested_clock_symbols = [k for k in requested if k.startswith("CONFIG_STM32_CLOCK_REF_")]
        if len(requested_clock_symbols) == 1:
            requested_label = [label for label, spec in profile["clocks"].items()
                               if spec["symbol"] == requested_clock_symbols[0]]
            if requested_label and requested_label[0] != clock_label and len(clocks) == 0:
                raise ValidationError("requested clock reference was not honored")
        clock_hz = clock_spec.get("hz", profile["clock_hz"])
        if _int(effective.get("CONFIG_CLOCK_FREQ"), None) != clock_hz:
            raise ValidationError("effective core clock does not match profile")
        if family != "AVR" and _int(effective.get("CONFIG_FLASH_SIZE"), None) not in (None, profile["flash_size"]):
            raise ValidationError("effective flash size does not match profile")
        return {
            "bootloader": {"label": boot_label, "symbol": boot_spec["symbol"], "offset": offset},
            "interface": {"label": if_label, "symbol": if_spec["symbol"], "kind": kind, "baud": baud},
            "clock": {"label": clock_label, "symbol": clock_spec["symbol"]},
            "effective_mcu": _norm(effective.get("CONFIG_MCU")),
            "flash_size": profile["flash_size"],
            "ram_start": profile["ram_start"],
            "ram_size": profile["ram_size"],
            "clock_hz": clock_hz,
            "low_level_options": effective.get("CONFIG_LOW_LEVEL_OPTIONS") == "y",
        }

    def _publish(self, build_id, output_dir, files, manifest):
        os.makedirs(self.output_root, exist_ok=True)
        final = os.path.join(self.output_root, build_id)
        if os.path.exists(final):
            raise BuildError("refusing to overwrite an existing build output")
        tmp = os.path.join(self.output_root, ".tmp-" + build_id)
        if os.path.exists(tmp):
            shutil.rmtree(tmp)
        os.makedirs(tmp)
        for src, dst in files:
            shutil.copy2(src, os.path.join(tmp, dst))
        with open(os.path.join(tmp, "manifest.json"), "w") as f:
            json.dump(manifest, f, indent=2, sort_keys=True)
        os.rename(tmp, final)
        return final

    def build(self, config_text, build_id=None, cancel_event=None, source_dir=None):
        """Build one firmware image in a fresh workspace.

        ``source_dir`` is a test-only injection point; normal service builds
        always extract the pinned, hash-verified archive.
        """
        build_id = build_id or uuid.uuid4().hex
        self._cancel.clear()
        if cancel_event is not None:
            if cancel_event.is_set():
                raise BuildCancelled("build cancelled before start")
            # A caller-owned event is polled by a small monitor thread.
            def watch():
                while not self._cancel.is_set():
                    if cancel_event.is_set():
                        self._set_cancel()
                        return
                    time.sleep(0.2)
            t = threading.Thread(target=watch, daemon=True)
            t.start()
        try:
            self.preflight()
        except BuildError:
            raise
        self._check_disk()
        requested, _unset = parse_kconfig(config_text)
        profile = None
        if "CONFIG_MCU" in requested:
            profile = profile_by_mcu(_norm(requested.get("CONFIG_MCU")))
        else:
            # Allow a minimal Qt/UI config that selects the model symbol and
            # lets Kconfig supply CONFIG_MCU; require exactly one known model.
            candidates = [p for p in PROFILES.values()
                          if requested.get(p.get("model_symbol")) == "y"]
            if len(candidates) == 1:
                profile = candidates[0]
        if not profile:
            raise ValidationError("unsupported MCU/config: %r" % requested.get("CONFIG_MCU"))
        self._check_profile_tools(profile)

        os.makedirs(self.workspace_root, exist_ok=True)
        os.makedirs(self.logs_root, exist_ok=True)
        workspace = tempfile.mkdtemp(prefix="build-%s-" % build_id, dir=self.workspace_root)
        source = os.path.join(workspace, "klipper")
        log_path = os.path.join(workspace, "build.log")
        try:
            with open(log_path, "w") as log:
                log.write("build_id=%s\nsource_version=%s\nsource_commit=%s\n" %
                          (build_id, PINNED_SOURCE_VERSION, PINNED_SOURCE_COMMIT))
                if source_dir:
                    if not os.path.isdir(source_dir):
                        raise DependencyError("test source directory is missing")
                    shutil.copytree(source_dir, source, symlinks=True)
                else:
                    os.makedirs(source)
                    try:
                        self._extract_pinned_source(source)
                    except (BuildError, tarfile.TarError, OSError) as ex:
                        log.write("source extraction error: %s\n" % ex)
                        raise BuildError("failed to extract Klipper source: %s" % ex,
                                         self._tail(log_path))
                with open(os.path.join(source, ".config"), "w") as f:
                    f.write(config_text)
                if self.version_value:
                    with open(os.path.join(source, "klippy", ".version"), "w") as f:
                        f.write(self.version_value + "\n")
                rc = self._run(["make", "olddefconfig"], source, log)
                if rc != 0:
                    raise ValidationError("make olddefconfig failed", self._tail(log_path))
                with open(os.path.join(source, ".config")) as f:
                    effective_text = f.read()
                effective, effective_unset = parse_kconfig(effective_text)
                # Kconfig writes disabled symbols as "# CONFIG_X is not set".
                # Treat those as explicit "n" during request validation so a
                # caller can deliberately disable optional features instead of
                # being told that Kconfig dropped the requested key.
                effective_checked = dict(effective)
                for key in effective_unset:
                    effective_checked.setdefault(key, "n")
                facts = self._validate_effective(requested, effective_checked, profile)
                # Use the effective config as the canonical request for artifacts.
                config_sha = hashlib.sha256(config_text.encode("utf-8")).hexdigest()
                rc = self._run(["make", "clean"], source, log)
                if rc != 0:
                    raise BuildError("make clean failed", self._tail(log_path))
                rc = self._run(["make", "-j%d" % self.jobs], source, log)
                if rc != 0:
                    raise BuildError("Klipper MCU compilation failed", self._tail(log_path))
                out = os.path.join(source, "out")
                bin_path = os.path.join(out, "klipper.bin")
                elf_path = os.path.join(out, "klipper.elf")
                hex_path = os.path.join(out, "klipper.elf.hex")
                uf2_path = os.path.join(out, "klipper.uf2")
                if not os.path.isfile(elf_path):
                    raise BuildError("build did not produce klipper.elf", self._tail(log_path))
                is_avr = profile.get("machine") == "avr"
                is_rp2040 = profile.get("family") == "RP2040"
                if is_avr:
                    if not os.path.isfile(hex_path):
                        raise BuildError("AVR build did not produce klipper.elf.hex", self._tail(log_path))
                    primary_name = "klipper.elf.hex"
                elif is_rp2040:
                    if not os.path.isfile(uf2_path):
                        raise BuildError("RP2040 build did not produce klipper.uf2", self._tail(log_path))
                    primary_name = "klipper.uf2"
                else:
                    if not os.path.isfile(bin_path):
                        raise BuildError("build did not produce klipper.bin", self._tail(log_path))
                    primary_name = "klipper.bin"
                # Apply the selected bootloader offset to the profile used by ELF validation.
                check_profile = dict(profile)
                check_profile["bootloader_offset"] = facts["bootloader"]["offset"]
                val = elfcheck.validate_firmware(check_profile, elf_path,
                                                 None if (is_avr or is_rp2040) else bin_path)
                dict_path = os.path.join(out, "klipper.dict")
                embedded = None
                build_versions = None
                if os.path.isfile(dict_path):
                    try:
                        with open(dict_path) as f:
                            d = json.load(f)
                        embedded = d.get("version")
                        build_versions = d.get("build_versions")
                    except Exception:
                        raise ValidationError("could not parse out/klipper.dict")
                if not embedded:
                    raise ValidationError("build did not embed version metadata")
                if self.version_value and embedded.split("-")[0] != self.version_value:
                    raise ValidationError("embedded version %r does not match requested %r" %
                                          (embedded, self.version_value))
                # Tool versions are recorded for the manifest.
                tool_versions = {}
                for name, args in (("arm_gcc", ["arm-none-eabi-gcc", "--version"]),
                                   ("avr_gcc", ["avr-gcc", "--version"]),
                                   ("make", ["make", "--version"]),
                                   ("cpp", ["cpp", "--version"])):
                    try:
                        p = subprocess.run(args, env=self.env, stdout=subprocess.PIPE,
                                           stderr=subprocess.STDOUT, text=True, timeout=15)
                        tool_versions[name] = p.stdout.splitlines()[0] if p.stdout else ""
                    except Exception as ex:
                        tool_versions[name] = "unknown: %s" % ex
                crystal_verified = bool(profile.get("verified_clock_ref") and
                                        profile["verified_clock_ref"] == facts["clock"]["label"])
                eligibility = evaluate_eligibility(
                    profile, facts, structural_valid=True, effective_config_valid=True,
                    source_version=PINNED_SOURCE_VERSION,
                    source_commit=PINNED_SOURCE_COMMIT,
                    source_archive_sha256=self.source_sha256)
                manifest = {
                    "schema": "sonicpad-mcu-build/2",
                    "build_id": build_id,
                    "status": "success",
                    "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "source": {
                        "archive_sha256": self.source_sha256,
                        "version": PINNED_SOURCE_VERSION,
                        "commit": PINNED_SOURCE_COMMIT,
                    },
                    "toolchain": tool_versions,
                    "config_sha256": config_sha,
                    "effective_config": {
                        "mcu": facts["effective_mcu"],
                        "flash_size": facts["flash_size"],
                        "ram_start": facts["ram_start"],
                        "ram_size": facts["ram_size"],
                        "clock_hz": facts["clock_hz"],
                        "low_level_options": facts["low_level_options"],
                    },
                    "selected": {
                        "bootloader": facts["bootloader"],
                        "interface": facts["interface"],
                        "clock": facts["clock"],
                    },
                    "outputs": {},
                    "validation": val,
                    "version": {
                        "requested": self.version_value,
                        "embedded": embedded,
                        "verified": True,
                    },
                    "build_versions": build_versions,
                    "flash_eligibility": {
                        "offline_build_valid": True,
                        "crystal_verified": crystal_verified,
                        "structural_binary_valid": eligibility["structural_binary_valid"],
                        "effective_config_valid": eligibility["effective_config_valid"],
                        "known_board_profile_matched": eligibility["known_board_profile_matched"],
                        "known_board_profile_id": eligibility["known_board_profile_id"],
                        "known_board_profile_name": eligibility["known_board_profile_name"],
                        "known_board_mismatches": eligibility["known_board_mismatches"],
                        "actual_hardware_validated": eligibility["actual_hardware_validated"],
                        "physical_flash_eligible": eligibility["physical_flash_eligible"],
                        "reason": eligibility["reason"],
                    },
                }
                # Copy all produced firmware files; preserve original names.
                produced = [(elf_path, "klipper.elf")]
                if os.path.isfile(bin_path):
                    produced.append((bin_path, "klipper.bin"))
                if os.path.isfile(hex_path):
                    produced.append((hex_path, "klipper.elf.hex"))
                if os.path.isfile(uf2_path):
                    produced.append((uf2_path, "klipper.uf2"))
                for p, name in produced:
                    manifest["outputs"][name] = {"bytes": os.path.getsize(p),
                                                 "sha256": sha256_file(p)}
                # Copy build log only after successful validation.
                log.flush()
                manifest["build_log_sha256"] = sha256_file(log_path)
                final = self._publish(build_id, None, produced, manifest)
                shutil.copy2(log_path, os.path.join(final, "build.log"))
                result = {
                    "build_id": build_id,
                    "status": "success",
                    "manifest": manifest,
                    "output_dir": final,
                    "config_url": os.path.join(final, primary_name),
                }
                return result
        except BuildError as ex:
            # Never publish a partial/old firmware. Keep only the failure log.
            try:
                failure_log = os.path.join(self.logs_root, build_id + ".failure.log")
                if os.path.isfile(log_path):
                    shutil.copy2(log_path, failure_log)
                    if not ex.log_tail:
                        ex.log_tail = self._tail(log_path)
            except Exception:
                pass
            raise
        finally:
            if not self.preserve_workspace:
                shutil.rmtree(workspace, ignore_errors=True)
