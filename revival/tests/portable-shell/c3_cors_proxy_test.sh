set -e
sed -e 's#pid /tmp/nginx-moonraker.pid;#pid /tmp/nginx-c3-test.pid;#' \
    -e 's#error_log /tmp/nginx-moonraker-error.log info;#error_log /tmp/nginx-c3-test-error.log info;#' \
    -e 's#listen 127.0.0.1:7125;#listen 127.0.0.1:17124;#' \
    /tests/nginx-moonraker-cors.conf > /tmp/nginx-c3-test.conf
nginx -c /tmp/nginx-c3-test.conf 2>/tmp/nginx-c3-test-start.log
sleep 1
echo "== allowed origin preflight =="
curl -sS -D - -o /dev/null -X OPTIONS -H 'Origin: http://127.0.0.1:8000' -H 'Access-Control-Request-Method: POST' -H 'Access-Control-Request-Headers: CXSW-OS-LANG' http://127.0.0.1:17124/server/info 2>&1 | head -15
echo "== disallowed origin preflight =="
curl -sS -D - -o /dev/null -X OPTIONS -H 'Origin: http://evil.example' -H 'Access-Control-Request-Method: POST' -H 'Access-Control-Request-Headers: CXSW-OS-LANG' http://127.0.0.1:17124/server/info 2>&1 | head -15
echo "== actual GET =="
curl -sS -D - -o /dev/null -H 'Origin: http://127.0.0.1:8000' http://127.0.0.1:17124/server/info 2>&1 | head -15
kill $(cat /tmp/nginx-c3-test.pid) 2>/dev/null || true