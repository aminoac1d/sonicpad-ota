sha256sum /usr/share/web/pad/main.qml /usr/share/web/pad/config.json /usr/share/fluidd-pad/index.html /usr/bin/qt-browser /usr/share/klipper-brain/CrealityPrint/version 2>/dev/null
echo '---'
cat /usr/share/web/pad/config.json | head -c 400; echo
echo '---'
grep -o 'fluidd[^<]*' /usr/share/fluidd/index.html 2>/dev/null | head -3
echo '--- swu/boot ---'
cat /proc/cmdline; echo
cat /etc/openwrt_release 2>/dev/null | head -3