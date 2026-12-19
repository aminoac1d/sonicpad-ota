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
        rows.append((rss,pid,cmd[:150]))
    except Exception: pass
for rss,pid,cmd in sorted(rows, reverse=True)[:25]:
    print(f"{rss/1048576:.1f} MB rss {pid} {cmd}")
print('sum_rss_mb', round(sum(r[0] for r in rows)/1048576,1))
PY