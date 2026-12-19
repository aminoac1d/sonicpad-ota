#!/bin/bash
set -e
K=/root/c2/src/klipper-0.14.0
PY=/root/c2/python/bin/python3.12
SITE="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/klipper"
mkdir -p /root/c2/runtime/gcodes
cat > /root/c2/runtime/config/printer-sim-full.cfg <<'EOF'
[mcu]
serial: /tmp/klipper_host_mcu

[printer]
kinematics: cartesian
max_velocity: 300
max_accel: 3000
max_z_velocity: 5
max_z_accel: 100

[stepper_x]
step_pin: gpiochip0/gpio0
dir_pin: gpiochip0/gpio1
enable_pin: !gpiochip0/gpio2
microsteps: 16
rotation_distance: 40
endstop_pin: ^gpiochip0/gpio3
position_endstop: 0
position_max: 235
homing_speed: 50

[stepper_y]
step_pin: gpiochip0/gpio4
dir_pin: gpiochip0/gpio5
enable_pin: !gpiochip0/gpio6
microsteps: 16
rotation_distance: 40
endstop_pin: ^gpiochip0/gpio7
position_endstop: 0
position_max: 235
homing_speed: 50

[stepper_z]
step_pin: gpiochip0/gpio8
dir_pin: gpiochip0/gpio9
enable_pin: !gpiochip0/gpio10
microsteps: 16
rotation_distance: 8
endstop_pin: ^gpiochip0/gpio11
position_endstop: 0
position_max: 270
homing_speed: 5

[extruder]
step_pin: gpiochip0/gpio12
dir_pin: gpiochip0/gpio13
enable_pin: !gpiochip0/gpio14
microsteps: 16
rotation_distance: 33.500
nozzle_diameter: 0.400
filament_diameter: 1.750
heater_pin: pwmchip0/pwm0
sensor_type: EPCOS 100K B57560G104F
sensor_pin: analog0
control: pid
pid_kp: 21.527
pid_ki: 1.63
pid_kd: 118.4
min_temp: 0
max_temp: 300

[heater_bed]
heater_pin: pwmchip0/pwm1
sensor_type: EPCOS 100K B57560G104F
sensor_pin: analog1
control: watermark
min_temp: 0
max_temp: 110

[fan]
pin: pwmchip0/pwm2

[heater_fan hotend_fan]
pin: gpiochip0/gpio15
heater: extruder
heater_temp: 50.0
fan_speed: 1.0

[display_status]
[pause_resume]
[virtual_sdcard]
path: /root/c2/runtime/gcodes
EOF
cd "$K"
printf 'G4 P100\nM105\n' > /root/c2/test-sim-full.gcode
rm -f /root/c2/klipper-simfull.log /root/c2/klipper-simfull.out
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$SITE" timeout 90 qemu-aarch64 -L /root/sp_rootfs "$PY" klippy/klippy.py /root/c2/runtime/config/printer-sim-full.cfg -i /root/c2/test-sim-full.gcode -o /root/c2/klipper-simfull.out -d /root/c2/src/klipper-0.14.0/out/klipper.dict -l /root/c2/klipper-simfull.log -v > /root/c2/klipper-simfull.stdout 2>&1
echo "rc=$?"
grep -nE "Config error|error|Error|Traceback|Printer is ready|Configured MCU|Loaded MCU|M105|ok" /root/c2/klipper-simfull.log | head -30
tail -15 /root/c2/klipper-simfull.log