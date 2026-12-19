#!/usr/bin/env python3
"""Static inventory of the SonicPad CrealityPrint Cython modules (offline).

Writes artifacts/phase0b/cython_inventory.json with, per module:
 path, module, bytes, sha256, all printable strings (bounded), keyword hits,
 paths, commands, suspicious imports and category hints.
"""
import os, re, json, hashlib, sys

ROOT = r"H:\Ai projects\SonicPad"
APP = os.path.join(ROOT, r"artifacts\rootfs-subset\usr\share\klipper-brain\CrealityPrint")
OUT = os.path.join(ROOT, r"artifacts\phase0b")

CATS = {
    "openwrt_uci": [r"\buci\b", r"/etc/config", r"ubus", r"procd", r"rc\.common", r"init\.d", r"swupdate", r"fw_setenv", r"fw_printenv", r"nsswitch", r"opkg"],
    "network": [r"\bwifi\b", r"wlan", r"ssid", r"ifconfig", r"\biw\b", r"iwlist", r"nmcli", r"udhcpc", r"wpa_supplicant", r"ethernet", r"eth0", r"br-lan", r"hostapd", r"wpa_passphrase", r"static_ip", r"dhcp", r"gateway", r"dns"],
    "display_brightness": [r"brightness", r"backlight", r"/sys/class/backlight", r"\blcd\b", r"display", r"screen"],
    "usb_storage": [r"/mnt/", r"UDISK", r"exUDISK", r"\busb\b", r"mount", r"umount", r"lsblk", r"\bdf\b", r"/dev/sd", r"mmcblk"],
    "camera_audio": [r"camera", r"v4l2", r"rtsp", r"video", r"\baudio\b", r"aplay", r"amixer", r"alsa", r"microphone", r"speaker", r"/dev/video", r"snapshot", r"photo", r"timelapse", r"time_lapse"],
    "printer_klipper": [r"klipper", r"moonraker", r"fluidd", r"mainsail", r"printer\.cfg", r"moonraker\.conf", r"gcode", r"\bstl\b", r"\bslice\b", r"serial", r"/dev/tty", r"mcu", r"firmware", r"thermistor", r"heater", r"extruder", r"homing", r"z_offset"],
    "multi_printer": [r"multi", r"batch", r"printer_list", r"thingsboard", r"mqtt", r"websocket", r"shangyun", r"cloud", r"master_cx", r"tbwebsocket"],
    "hardware": [r"\bgpio\b", r"\bpwm\b", r"i2c", r"\bspi\b", r"uart", r"\bcan\b", r"\badc\b", r"sensor", r"gsensor", r"watchdog", r"reboot", r"poweroff", r"fan", r"led", r"stress"],
    "shell_commands": [r"/bin/sh", r"/sbin/", r"/usr/sbin/", r"subprocess", r"os\.system", r"popen", r"check_output", r"check_call", r"os\.exec", r"curl", r"wget"],
    "filesystem": [r"/usr/share/", r"/etc/", r"/tmp/", r"/proc/", r"/sys/", r"/dev/", r"/root/", r"\.json", r"\.conf", r"\.ini", r"\.db", r"sqlite"],
    "cloud_https": [r"https?://", r"mqtt", r"token", r"secret", r"encrypt", r"sign", r"upload", r"download"],
}
COMPILED = {k: [re.compile(p, re.I) for p in v] for k, v in CATS.items()}

def printable_strings(data, minlen=4, limit=4000):
    out = []
    for m in re.finditer(rb"[ -~]{%d,}" % minlen, data):
        try:
            s = m.group().decode("ascii")
        except Exception:
            continue
        out.append((m.start(), s))
        if len(out) >= limit:
            break
    return out

def main():
    os.makedirs(OUT, exist_ok=True)
    entries = []
    for dirpath, _, files in os.walk(APP):
        for fn in sorted(files):
            if not fn.endswith(".cpython-37.so"):
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, APP).replace("\\", "/")
            module = rel[:-len(".cpython-37.so")].replace("/", ".")
            data = open(full, "rb").read()
            strs = printable_strings(data)
            texts = [s for _, s in strs]
            hits = {}
            for cat, pats in COMPILED.items():
                h = [s for s in texts if any(p.search(s) for p in pats)]
                if h:
                    hits[cat] = h[:25]
            paths = sorted({s for s in texts if s.startswith("/") and len(s) < 200})[:60]
            cmds = sorted({s for s in texts if re.search(r"(^| )(/usr/sbin/7z|/bin/|/sbin/|/usr/bin/|sh |cat |ifconfig |iw |wpa_|ubus|uci |brightness|systemctl|kill|reboot|poweroff|mount|umount|lsblk|df |stress|gsensor|raspi|i2c|spi|gpio|chmod|ln |cp |mv |rm |tar |unzip|curl|wget)", s) and len(s) < 300})[:60]
            entries.append({
                "module": module, "rel_path": rel, "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "category_hits": {k: v[:12] for k, v in hits.items()},
                "paths": paths,
                "commands": cmds,
                "strings": texts[:900],
            })
    entries.sort(key=lambda e: e["module"])
    with open(os.path.join(OUT, "cython_inventory.json"), "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=1, ensure_ascii=False)
    # compact keyword index for review
    with open(os.path.join(OUT, "cython_keyword_index.txt"), "w", encoding="utf-8") as f:
        for e in entries:
            cats = ",".join(sorted(e["category_hits"]))
            f.write(f"{e['module']:50s} {e['bytes']:9d}  {cats}\n")
    print("modules:", len(entries))

if __name__ == "__main__":
    main()
