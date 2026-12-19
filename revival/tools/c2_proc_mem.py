import os
for pid in sorted(os.listdir('/proc')):
    if not pid.isdigit():
        continue
    try:
        cmd = open(f'/proc/{pid}/cmdline','rb').read().replace(b'\x00', b' ').decode('utf-8','replace').strip()
        if 'python' not in cmd:
            continue
        d = {}
        for line in open(f'/proc/{pid}/status'):
            if ':' in line:
                k, v = line.split(':', 1)
                d[k] = v.strip()
        print(pid, d.get('VmRSS'), d.get('VmSize'), d.get('Threads'), 'threads', cmd[:200])
    except Exception:
        pass