#!/usr/bin/env python3
"""Phase 3F small-flash MCU engineering audit (offline, no hardware).

Builds the two generic builder profiles flagged by earlier phases (STM32F042 and
ATSAMD_SAMD21E15) with the pinned Klipper v0.14.0 source and the vendor ARM GCC
6.3.1 toolchain.  It records the baseline link overflows, an upstream-style
limited-code-size feature reduction, ELF section and stack/RAM budgets, and
symbol-size changes.  Baseline ELFs, when produced, are deliberately linked
into an oversized diagnostic region and are NOT flashable; the valid evidence
is the minimal-feature candidate.

Neither profile is present in the 50-model BootGuide catalog.  The default
builder profiles are therefore left full-featured and fail closed; the audit
does not silently reduce a generic unknown-board build.

Run in the ARM64 vendor-QEMU Linux environment, for example:
  python3 /mnt/h/Ai projects/SonicPad/sources/github/sonicpad-ota/revival/tools/\
      phase3f_small_flash_audit.py --work /root/phase3f-smallflash-probe
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO))
from mcu_builder.core import Builder  # noqa: E402

SOURCE_COMMIT = "c9559fa04ec6b11fb1a9a1610903546319fcf310"
SOURCE_VERSION = "v0.14.0"
SOURCE_SHA = "ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03"
VENDOR_ROOT = Path("/root/phase3e-build/final-extract")
VENDOR_ARM_BIN = VENDOR_ROOT / "usr/share/gcc-arm-none-eabi/bin"

DISABLES = (
    ("CONFIG_WANT_SOFTWARE_I2C", "bit-banged I2C"),
    ("CONFIG_WANT_LIS2DW", "LIS2DW/LIS3DH accelerometers"),
    ("CONFIG_WANT_LDC1612", "LDC1612 eddy-current sensor"),
    ("CONFIG_WANT_HX71X", "HX711/HX717 ADC"),
    ("CONFIG_WANT_CS1237", "CS1237 ADC"),
    ("CONFIG_WANT_ADS1220", "ADS1220 ADC"),
    ("CONFIG_WANT_ADS131M0X", "ADS131M0x ADC"),
    ("CONFIG_WANT_TRIGGER_ANALOG", "analog homing/probing trigger"),
    ("CONFIG_WANT_NEOPIXEL", "neopixel LED output"),
)

BASE_F042 = """# CONFIG_LOW_LEVEL_OPTIONS is not set
CONFIG_MACH_STM32=y
CONFIG_MACH_STM32F042=y
CONFIG_BOARD_DIRECTORY="stm32"
CONFIG_MCU="stm32f042x6"
CONFIG_STM32_FLASH_START_2000=y
CONFIG_STM32_SERIAL_USART1=y
CONFIG_SERIAL_BAUD=250000
"""
BASE_SAMD = """CONFIG_MACH_ATSAMD=y
CONFIG_MACH_SAMD21E15=y
CONFIG_BOARD_DIRECTORY="atsamd"
CONFIG_MCU="samd21e15a"
CONFIG_SAMD_FLASH_START_0000=y
CONFIG_CLOCK_REF_X32K=y
CONFIG_ATSAMD_USB=y
"""


def minimal_config(base):
    lines = base.splitlines()
    out = []
    for line in lines:
        out.append(line)
    # Insert the disabled symbols before BOARD_DIRECTORY for readability.
    ins = next(i for i, l in enumerate(out) if l.startswith("CONFIG_BOARD_DIRECTORY="))
    out[ins:ins] = ["%s=n" % sym for sym, _ in DISABLES]
    return "\n".join(out) + "\n"


CASES = {
    "STM32F042": {"base": BASE_F042, "minimal": minimal_config(BASE_F042)},
    "SAMD21E15": {"base": BASE_SAMD, "minimal": minimal_config(BASE_SAMD)},
}
SLUGS = {"STM32F042": "f042", "SAMD21E15": "samd21e15"}


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_env():
    env = os.environ.copy()
    env["QEMU_LD_PREFIX"] = str(VENDOR_ROOT)
    env["PATH"] = str(VENDOR_ARM_BIN) + ":/usr/bin:" + env.get("PATH", "")
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    return env


def build(work, name, config):
    os.environ["QEMU_LD_PREFIX"] = str(VENDOR_ROOT)
    bconf = {
        "source_archive": str(REPO / "mcu_builder/sources/klipper-v0.14.0.tar.gz"),
        "source_sha256": SOURCE_SHA,
        "workspace_root": str(work / "workspaces"),
        "output_root": str(work / "builds"),
        "logs_root": str(work / "logs"),
        "toolchain_paths": [str(VENDOR_ARM_BIN), "/usr/bin"],
        "jobs": 8, "timeout_seconds": 600, "min_free_bytes": 64 * 1024 * 1024,
        "version": "%s+%s" % (SOURCE_VERSION, SOURCE_COMMIT[:7]),
        "preserve_workspace": True,
    }
    bid = "probe-" + name
    final = work / "builds" / bid
    if (final / "manifest.json").is_file():
        return {"result": "success", "manifest": json.loads((final / "manifest.json").read_text()),
                "output_dir": final, "reused": True}
    t0 = time.time()
    try:
        r = Builder(bconf).build(config, build_id=bid)
        return {"result": "success", "manifest": r["manifest"], "output_dir": final,
                "reused": False, "seconds": round(time.time() - t0, 1)}
    except Exception as ex:
        return {"result": "failed", "error": type(ex).__name__ + ": " + str(ex),
                "seconds": round(time.time() - t0, 1)}


def newest_workspace(work, bid):
    ds = sorted((work / "workspaces").glob("build-" + bid + "-*"), key=lambda p: p.stat().st_mtime)
    return ds[-1] / "klipper" if ds else None


def nm_symbols(elf):
    p = subprocess.run(["/usr/bin/arm-none-eabi-nm", "--format=posix", "-S",
                        "--size-sort", str(elf)], capture_output=True, text=True, check=True)
    rows = []
    for line in p.stdout.splitlines():
        parts = line.split()
        if len(parts) == 4:
            name, typ, addr, size = parts
            try:
                size = int(size, 16)
            except ValueError:
                continue
            if typ not in "TtWw":
                continue
            base = re.sub(r"\.lto_priv\.\d+$", "", name)
            rows.append({"name": base, "size": size, "type": typ})
    return rows


def size_sections(elf):
    p = subprocess.run(["/usr/bin/arm-none-eabi-size", "-A", str(elf)],
                       capture_output=True, text=True, check=True)
    out = {}
    for line in p.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0].startswith("."):
            try:
                out[parts[0]] = {"size": int(parts[1]), "addr": parts[2]}
            except ValueError:
                pass
    return out


def diag_relink(work, bid, f042):
    ws = newest_workspace(work, bid)
    if not ws:
        return {"error": "baseline workspace missing"}
    ld = ws / "out/src/generic/armcm_link.ld"
    text = ld.read_text(encoding="utf-8")
    if "LENGTH = 0xC000" not in text and "LENGTH = 0x10000" not in text:
        new_len = "0xC000" if f042 else "0x10000"
        text, n = re.subn(r"(rom \(rx\) : ORIGIN = \S+ , LENGTH = )0x[0-9A-Fa-f]+",
                          r"\g<1>" + new_len, text, count=1)
        if n != 1:
            return {"error": "rom linker line not found"}
        ld.write_text(text, encoding="utf-8")
    mk = ws / "Makefile"
    mt = mk.read_text(encoding="utf-8")
    if "klipper.map" not in mt:
        mt = mt.replace("$(CFLAGS_klipper.elf) -o $@",
                        "$(CFLAGS_klipper.elf) -Wl,-Map=$(OUT)klipper.map -o $@")
        mk.write_text(mt, encoding="utf-8")
        elf = ws / "out/klipper.elf"
        if elf.exists():
            elf.unlink()
    p = subprocess.run(["make", "-j8"], cwd=str(ws), env=run_env(),
                       capture_output=True, text=True, timeout=240)
    return {"rc": p.returncode, "tail": (p.stdout + p.stderr).splitlines()[-5:],
            "workspace": str(ws), "elf": str(ws / "out/klipper.elf"),
            "map": str(ws / "out/klipper.map")}


def read_baseline(work, slug, f042):
    info = diag_relink(work, "probe-" + slug + "-baseline", f042)
    if info.get("rc") != 0:
        return info
    elf = Path(info["elf"])
    map_path = Path(info["map"])
    sections = size_sections(elf)
    return {
        "note": "diagnostic-only relink with enlarged ROM; NOT flashable",
        "elf_sha256": sha_file(elf),
        "map_sha256": sha_file(map_path),
        "sections": sections,
        "symbols": nm_symbols(elf),
    }


def symbol_delta(base_symbols, new_symbols):
    b = {}
    for r in base_symbols:
        b.setdefault(r["name"], r["size"])
    n = {}
    for r in new_symbols:
        n.setdefault(r["name"], r["size"])
    rows = []
    for name in sorted(set(b) | set(n)):
        rows.append({"name": name, "baseline": b.get(name, 0), "minimal": n.get(name, 0),
                     "delta": b.get(name, 0) - n.get(name, 0)})
    rows.sort(key=lambda r: (r["delta"], r["baseline"]), reverse=True)
    return rows[:20], len([r for r in rows if r["baseline"] and not r["minimal"]])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", type=Path, default=Path("/root/phase3f-smallflash-probe"))
    ap.add_argument("--evidence", type=Path,
                    default=REPO / "artifacts/phase3f/small-flash-audit.json")
    ap.add_argument("--rebuild", action="store_true", help="run builds if outputs/workspaces are absent")
    args = ap.parse_args(argv)
    work = args.work.resolve()
    if args.rebuild:
        for model, cfg in CASES.items():
            slug = SLUGS[model]
            for kind, key in (("baseline", "base"), ("minimal", "minimal")):
                name = "%s-%s" % (slug, kind)
                if not (work / "builds" / ("probe-" + name) / "manifest.json").is_file():
                    print("BUILD", name, flush=True)
                    out = build(work, name, cfg[key])
                    print(out.get("result"), out.get("error", ""), flush=True)

    catalog = json.loads((REPO / "artifacts/phase3f/bootguide-catalog.json").read_text())
    chips = sorted({str(e.get("chip_model", "")) for e in catalog["entries"]})
    targets = {}
    for model, cfg in CASES.items():
        slug = SLUGS[model]
        base_id = "probe-%s-baseline" % slug
        min_id = "probe-%s-upstream-minimal" % slug
        if (not args.rebuild and newest_workspace(work, base_id) is not None and
                (work / "logs" / (base_id + ".failure.log")).is_file()):
            baseline_result = {"result": "failed", "error": "reused prior failed baseline build"}
        else:
            baseline_result = build(work, "%s-baseline" % slug, cfg["base"])
        minimal_result = build(work, "%s-upstream-minimal" % slug, cfg["minimal"])
        if minimal_result["result"] != "success":
            raise SystemExit("minimal candidate failed for %s: %s" % (model, minimal_result))
        manifest = minimal_result["manifest"]
        out_dir = work / "builds" / min_id
        elf = out_dir / "klipper.elf"
        sections = size_sections(elf)
        symbols = nm_symbols(elf)
        val = manifest["validation"]
        flash_limit = int(val["flash_limit"])
        image_bytes = int(val["image_bytes"])
        ram_size = int(manifest["effective_config"]["ram_size"])
        ram_used = sum(sections.get(s, {}).get("size", 0)
                       for s in (".ram_vectortable", ".data", ".bss", ".stack"))
        base_diag = read_baseline(work, slug, model == "STM32F042")
        if "sections" not in base_diag:
            raise SystemExit("baseline diagnostic unavailable for %s: %s" % (model, base_diag))
        reductions, removed = symbol_delta(base_diag["symbols"], symbols)
        min_ws = newest_workspace(work, min_id)
        min_map = (min_ws / "out/klipper.map") if min_ws else None
        # The failed baseline log carries the original error/overflow.  Read the
        # failure log text as UTF-8 and extract only the two linker lines.
        log = work / "logs" / (base_id + ".failure.log")
        log_text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
        overflow = None
        m = re.search(r"region `rom' overflowed by (\d+) bytes", log_text)
        if m:
            overflow = int(m.group(1))
        targets[model] = {
            "profile_key": "STM32F042" if model == "STM32F042" else "ATSAMD_SAMD21E15",
            "family": "STM32" if model == "STM32F042" else "ATSAMD",
            "mcu": "stm32f042x6" if model == "STM32F042" else "samd21e15a",
            "bootloader": "8KiB bootloader; USART1" if model == "STM32F042" else "no bootloader; USB",
            "flash_size": int(manifest["effective_config"]["flash_size"]),
            "flash_budget": flash_limit,
            "ram_size": ram_size,
            "bootguide_board": False,
            "bootguide_chip_match": [c for c in chips if
                                     ("F042" in c if model == "STM32F042" else "SAMD21E15" in c)],
            "baseline": {
                "result": baseline_result["result"],
                "error": baseline_result.get("error"),
                "rom_overflow_bytes": overflow,
                "config_sha256": hashlib.sha256(cfg["base"].encode()).hexdigest(),
                "diagnostic_sections": base_diag["sections"],
                "diagnostic_text": base_diag["sections"].get(".text", {}).get("size"),
                "diagnostic_elf_sha256": base_diag["elf_sha256"],
                "diagnostic_map_sha256": base_diag["map_sha256"],
            },
            "minimal_candidate": {
                "result": "success",
                "config": cfg["minimal"],
                "config_sha256": manifest["config_sha256"],
                "image_bytes": image_bytes,
                "image_sha256": manifest["outputs"]["klipper.bin"]["sha256"],
                "elf_sha256": manifest["outputs"]["klipper.elf"]["sha256"],
                "flash_headroom": flash_limit - image_bytes,
                "text_size": sections.get(".text", {}).get("size"),
                "ram_used": ram_used,
                "ram_headroom": ram_size - ram_used,
                "sections": sections,
                "validation": val,
                "symbols": symbols[:20],
                "elf_sha256_evidence": sha_file(elf),
                "map_sha256": sha_file(min_map) if (min_map and min_map.is_file()) else None,
            },
            "symbol_reductions": reductions,
            "removed_function_symbols": removed,
            "decision": (
                "Not a BootGuide board and no stock/upstream printer wiring evidence. "
                "The upstream-style limited-code-size feature set fits, but the default "
                "generic profile stays full-featured and fails closed; no silent feature removal."
            ),
        }

    evidence = {
        "schema": "sonicpad-phase3f-small-flash-audit/1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "scope": "offline static/build audit only; no hardware or printer commands",
        "pinned_source": {"version": SOURCE_VERSION, "commit": SOURCE_COMMIT,
                          "archive_sha256": SOURCE_SHA},
        "upstream_references": {
            "HAVE_LIMITED_CODE_SIZE/optional_features": "src/Kconfig (menu at line 202); src/stm32/Kconfig:18; src/atsamd/Kconfig:17",
            "-Os": "src/stm32/Makefile:21; src/atsamd/Makefile:10",
            "upstream_f042_test_config": "test/configs/stm32f042.config (nine WANT_* options disabled)",
        },
        "catalog": {"entries": len(catalog["entries"]), "chip_models": chips},
        "feature_reduction": {
            "origin": "mirrors pinned Klipper test/configs/stm32f042.config limited-code-size test set",
            "disabled": [{"symbol": s, "feature": d} for s, d in DISABLES],
            "preserved_core": ["stepper", "endstop", "ADC", "SPI", "I2C", "hard PWM", "TMC UART", "buttons", "LCD", "accelerometers", "thermocouple", "sensor angle", "USB/serial"],
            "not_a_printer_profile": True,
        },
        "targets": targets,
    }
    args.evidence.parent.mkdir(parents=True, exist_ok=True)
    args.evidence.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"evidence": str(args.evidence),
                      "targets": {k: {"baseline": v["baseline"]["result"],
                                      "overflow": v["baseline"]["rom_overflow_bytes"],
                                      "minimal_bytes": v["minimal_candidate"]["image_bytes"],
                                      "headroom": v["minimal_candidate"]["flash_headroom"]}
                                  for k, v in targets.items()}}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
