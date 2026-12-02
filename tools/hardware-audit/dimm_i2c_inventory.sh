#!/bin/sh
# Read-only DIMM / SPD / I2C inventory. Does not scan SMBus addresses,
# load modules, read/write EEPROM bytes, or change device state.
set -u

echo "========== DIMM DMI TYPE 17 =========="
if command -v dmidecode >/dev/null 2>&1; then
    dmidecode --type 17 2>&1 | awk '
      /^[[:space:]]*(Serial Number|Asset Tag):/ {
        sub(/:.*/, ": [REDACTED]")
      }
      { print }
    '
else
    echo "dmidecode not installed"
fi

echo
echo "========== I2C ADAPTERS =========="
for D in /sys/class/i2c-adapter/i2c-*; do
    [ -e "$D" ] || continue
    echo "$D"
    [ -r "$D/name" ] && cat "$D/name"
done

echo
echo "========== I2C CLIENTS =========="
for D in /sys/bus/i2c/devices/*; do
    [ -e "$D" ] || continue
    case "$(basename "$D")" in
        i2c-*) continue ;;
    esac
    echo "[$D]"
    for A in name modalias; do
        [ -r "$D/$A" ] && echo "$A=$(cat "$D/$A")"
    done
    [ -L "$D/driver" ] && echo "driver=$(readlink -f "$D/driver")"
    [ -r "$D/eeprom" ] && echo "SPD EEPROM: PRESENT"
    for F in "$D"/temp*_input; do
        [ -r "$F" ] || continue
        echo "$(basename "$F")=$(cat "$F")"
    done
done

echo
echo "========== HWMON TEMPERATURES =========="
for H in /sys/class/hwmon/hwmon*; do
    [ -e "$H" ] || continue
    echo "[$H] name=$(cat "$H/name" 2>/dev/null)"
    for F in "$H"/temp*_input; do
        [ -r "$F" ] || continue
        echo "$(basename "$F")=$(cat "$F")"
    done
done

echo
echo "========== SPD / TEMPERATURE MODULES =========="
lsmod 2>/dev/null | grep -iE 'ee1004|jc42|spd5118|lm75|i2c_i801|i2c_smbus' || true
for M in ee1004 jc42 spd5118; do
    if command -v modinfo >/dev/null 2>&1; then
        modinfo "$M" 2>&1 | head -5
    fi
done

echo
echo "========== CORSAIR USB VENDOR 1B1C =========="
FOUND=0
for D in /sys/bus/usb/devices/*; do
    [ -r "$D/idVendor" ] || continue
    VID=$(cat "$D/idVendor")
    [ "$VID" = "1b1c" ] || continue
    FOUND=1
    echo "USB DEVICE: $D"
    for A in idVendor idProduct manufacturer product; do
        [ -r "$D/$A" ] && echo "$A=$(cat "$D/$A")"
    done
done
[ "$FOUND" -eq 1 ] || echo "No USB device with vendor ID 1b1c was enumerated."

echo
echo "Note: no SMBus address scan was performed."
