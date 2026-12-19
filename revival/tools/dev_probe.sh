echo '=== listening ==='
netstat -ltn 2>/dev/null | head -20
echo '=== processes ==='
ps w | grep -E 'qt-browser|manage.py|nginx|moonraker|klippy' | grep -v grep | head -10
echo '=== fluidd version ==='
cat /usr/share/fluidd/version.json 2>/dev/null | head -c 200; echo
cat /usr/share/fluidd-pad/version.json 2>/dev/null | head -c 200; echo
echo '=== moonraker version ==='
cat /usr/share/moonraker/moonraker/__init__.py 2>/dev/null | grep -i version | head -3