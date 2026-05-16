import paramiko

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect('192.168.100.105', username='root', password='cxsw-sonic_2023')

# Read updated init script
stdin, stdout, stderr = client.exec_command("cat /etc/init.d/klipper_service")
klipper_script = stdout.read().decode()
print(f"klipper_service: {len(klipper_script)} bytes")

client.close()

# Write to rootfs_extracted with LF endings
rootfs = r"C:\Users\Revi\Documents\AI\Sonicpad\rootfs_extracted"
klipper_path = f"{rootfs}\\etc\\init.d\\klipper_service"
with open(klipper_path, 'w', newline='\n') as f:
    f.write(klipper_script)
print(f"Written {klipper_path}")

# Touch c_helper.so in rootfs_extracted
import os
so_path = f"{rootfs}\\usr\\share\\klipper\\klippy\\chelper\\c_helper.so"
if os.path.exists(so_path):
    os.utime(so_path, None)
    print(f"Touched {so_path}")
else:
    print(f"WARNING: {so_path} not found!")
print("\nSync complete. Ready for build.")
