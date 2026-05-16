import paramiko
client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect('192.168.100.105', username='root', password='cxsw-sonic_2023')
def run(cmd):
    stdin, stdout, stderr = client.exec_command(cmd)
    exit_code = stdout.channel.recv_exit_status()
    return stdout.read().decode(), stderr.read().decode()

print("=== Fix Moonraker .git ===")
out, err = run("cd /usr/share/moonraker && ls -la .git/ | head -5")
print(f"Before: {out[:200]}")
# Check if double-nested
out, err = run("test -d /usr/share/moonraker/.git/.git && echo 'DOUBLE NESTED' || echo 'OK'")
is_double = 'DOUBLE' in out
print(f"Double nested? {is_double}")
if is_double:
    out, err = run("cd /usr/share/moonraker && mv .git/.git .git_real && rm -rf .git && mv .git_real .git")
    print(f"Fixed: {out[:100]}")
out, err = run("cd /usr/share/moonraker && git rev-parse HEAD 2>&1")
print(f"Moonraker HEAD: {out.strip()}")
out, err = run("cd /usr/share/moonraker && git config core.filemode false")
print(f"Set filemode: {out}")

print()
print("=== Fix Klipper git ===")
out, err = run("cd /usr/share/klipper && git config core.filemode false")
print(f"filemode set: {out}")
out, err = run("cd /usr/share/klipper && git ls-files lib/ 2>/dev/null | xargs git update-index --skip-worktree 2>/dev/null")
print(f"skip-worktree set: {out[:100] if out else 'OK'}")
out, err = run("cd /usr/share/klipper && git status --porcelain | wc -l")
print(f"modified: {out.strip()}")

print()
print("=== Restart Moonraker ===")
# Kill both PIDs
out, err = run("kill 1880 2>/dev/null; kill 7374 2>/dev/null; sleep 1")
out, err = run("ps | grep moonraker | grep -v grep | wc -l")
print(f"running after kill: {out.strip()}")
# Start fresh
out, err = run("/etc/init.d/moonraker_service start 2>&1")
print(f"start: {out[:200]}")
out, err = run("sleep 3 && ps | grep moonraker | grep -v grep | wc -l")
print(f"running after start: {out.strip()}")

# Check API
print()
print("=== Verify update status ===")
out, err = run("wget -qO- http://localhost:7125/machine/update/status 2>&1 | head -100")
print(out[:4000])

client.close()
