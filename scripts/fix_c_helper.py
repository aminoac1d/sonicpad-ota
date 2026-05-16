import paramiko, time
client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect('192.168.100.105', username='root', password='cxsw-sonic_2023')
def run(cmd):
    stdin, stdout, stderr = client.exec_command(cmd)
    exit_code = stdout.channel.recv_exit_status()
    return stdout.read().decode(), stderr.read().decode()

print("=== Before touch ===")
out, _ = run("ls -la /usr/share/klipper/klippy/chelper/c_helper.so")
print(out)
out, _ = run("ls -la /usr/share/klipper/klippy/chelper/*.c | head -3")
print(out)

print("=== Touch c_helper.so ===")
run("touch /usr/share/klipper/klippy/chelper/c_helper.so")

print("=== After touch ===")
out, _ = run("ls -la /usr/share/klipper/klippy/chelper/c_helper.so")
print(out)

print("=== Restart Klippy ===")
run("/etc/init.d/klipper_service restart 2>&1")
time.sleep(5)

out, _ = run("ps | grep klippy | grep -v grep | wc -l")
print(f"Klippy running: {out.strip()}")

out, _ = run("ls -la /tmp/klippy_uds 2>/dev/null || echo 'NO UDS'")
print(f"UDS socket: {out.strip()}")

out, _ = run("tail -5 /mnt/UDISK/printer_logs/klippy.log 2>/dev/null")
print(f"Last log lines: {out.strip()[:200]}")

# Add touch to init script to prevent this on boot
out, _ = run("grep 'touch.*c_helper' /etc/init.d/klipper_service")
if not out.strip():
    print()
    print("=== Adding c_helper touch to init script ===")
    out, _ = run("cat /etc/init.d/klipper_service")
    script = out
    old = "# Fix git to ignore filemode changes and excluded lib/"
    new = "    # Touch c_helper.so to prevent rebuild (no gcc on device)\n    touch /usr/share/klipper/klippy/chelper/c_helper.so 2>/dev/null\n\n    # Fix git to ignore filemode changes and excluded lib/"
    script = script.replace(old, new)
    stdin, stdout, stderr = client.exec_command("cat > /etc/init.d/klipper_service")
    stdin.write(script)
    stdin.channel.shutdown_write()
    stdout.channel.recv_exit_status()
    out, _ = run("grep 'touch.*c_helper' /etc/init.d/klipper_service")
    print(f"Verified: {out.strip()}")
else:
    print("c_helper touch already in init script")

client.close()
print("Done")
