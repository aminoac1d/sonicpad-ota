echo "===== user processes ====="
ps 2>&1 | grep -v '\[' | head -50
echo "===== exUDISK ====="
ls -ld /mnt/exUDISK 2>&1
grep exUDISK /proc/mounts || echo "exUDISK not mounted"
echo "===== process RSS (read-only /proc) ====="
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3.7 -B -S - <<'PY'
import os,glob
rows=[]
for p in glob.glob('/proc/[0-9]*'):
    try:
        pid=int(os.path.basename(p))
        cmd=open(p+'/cmdline','rb').read().replace(b'\0',b' ').decode('utf-8','replace').strip()
        if not cmd: continue
        st=open(p+'/statm').read().split()
        rss=int(st[1])*4096
        rows.append((rss,pid,cmd[:130]))
    except Exception: pass
for rss,pid,cmd in sorted(rows, reverse=True)[:25]:
    print(f"{rss/1024:.1f} MB rss {pid} {cmd}")
print('sum_rss_mb', sum(r[0] for r in rows)/1048576)
PY
echo "===== temp/overlay writes? nothing written by this probe ====="