import paramiko
client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect('192.168.100.105', username='root', password='cxsw-sonic_2023')
def run(cmd):
    stdin, stdout, stderr = client.exec_command(cmd)
    exit_code = stdout.channel.recv_exit_status()
    return stdout.read().decode(), stderr.read().decode()

print("=== Current state ===")
out, _ = run("test -f /usr/share/klipper/.git/shallow && echo SHALLOW || echo FULL")
print(f"Repo: {out.strip()}")

print()
print("=== Unshallowing Klipper repo ===")
out, err = run("cd /usr/share/klipper && git fetch --unshallow origin 2>&1")
print(f"Result: {out[:500]}")

print()
print("=== After unshallow ===")
out, _ = run("test -f /usr/share/klipper/.git/shallow && echo STILL SHALLOW || echo FULL")
print(f"Repo: {out.strip()}")

out, _ = run("cd /usr/share/klipper && git rev-list --count HEAD")
print(f"Commit count: {out.strip()}")

out, _ = run("cd /usr/share/klipper && git describe --tags --dirty 2>&1")
print(f"describe: {out.strip()}")

out, _ = run("cd /usr/share/klipper && git describe --tags --dirty --always 2>&1")
print(f"describe always: {out.strip()}")

# Verify v0.13.0 is now ancestor
out, _ = run("cd /usr/share/klipper && git merge-base --is-ancestor v0.13.0 HEAD && echo YES || echo NO")
print(f"v0.13.0 ancestor: {out.strip()}")

out, _ = run("cd /usr/share/klipper && git log --oneline -3")
print(f"Recent commits:\n{out}")

client.close()
