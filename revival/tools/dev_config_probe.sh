echo "=== machine.yaml ==="; cat /mnt/UDISK/.crealityprint/machine.yaml 2>/dev/null | head -40
echo "=== multiprinter.yaml ==="; cat /mnt/UDISK/.crealityprint/multiprinter.yaml 2>/dev/null | head -60
echo "=== default_printer.yaml ==="; cat /mnt/UDISK/.crealityprint/default_printer.yaml 2>/dev/null | head -60
echo "=== current_machine.yaml ==="; cat /mnt/UDISK/.crealityprint/current_machine.yaml 2>/dev/null | head -30
echo "=== QtStorage.json ==="; cat /mnt/UDISK/QtStorage.json 2>/dev/null | head -c 1500; echo
echo "=== QtConfig.config ==="; cat /mnt/UDISK/QtConfig.config 2>/dev/null | head -40
echo "=== udisk list ==="; ls /mnt/UDISK/.crealityprint | head -30