#!/bin/bash
# E1b: find the Debian package that provides QtQuick.VirtualKeyboard.Plugins.
set -uo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends qml-module-qtquick-virtualkeyboard qtvirtualkeyboard-plugin >/dev/null 2>&1
echo "== package files =="
dpkg -L qml-module-qtquick-virtualkeyboard 2>/dev/null | grep -E "qml|Plugins" | head -10
dpkg -L qtvirtualkeyboard-plugin 2>/dev/null | head -10
echo "== qml dirs on disk =="
find /usr/lib -type d -name "VirtualKeyboard*" 2>/dev/null | head
find /usr/lib -type d -name "Plugins" -path "*VirtualKeyboard*" 2>/dev/null | head
echo "== apt search =="
apt-cache search virtualkeyboard 2>/dev/null | head -10
