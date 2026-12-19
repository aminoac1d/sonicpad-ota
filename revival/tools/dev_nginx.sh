grep -n 'listen' /etc/nginx/nginx.conf | head -20
echo '--- root/index lines ---'
grep -nE 'root |index |alias ' /etc/nginx/nginx.conf | head -25
echo '--- server 8000 block ---'
sed -n '/listen 8000/,/^    }/p' /etc/nginx/nginx.conf | head -30