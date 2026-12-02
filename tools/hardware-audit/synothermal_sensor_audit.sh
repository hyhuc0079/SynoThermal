#!/bin/sh
# SynoThermal Hardware Sensor Discovery
# Read-only inventory/probe for Synology DSM. Does NOT load modules, write PWM,
# run SMART self-tests, or change disk/controller settings.

umask 077
STAMP=$(date +%Y%m%d-%H%M%S 2>/dev/null)
[ -n "$STAMP" ] || STAMP=unknown-time
OUT=${1:-"./SynoThermal-Hardware-Audit-${STAMP}.txt"}

# Ensure the report can be created before redirecting output.
if ! : > "$OUT" 2>/dev/null; then
    OUT="/tmp/SynoThermal-Hardware-Audit-${STAMP}.txt"
    if ! : > "$OUT" 2>/dev/null; then
        echo "ERROR: cannot create report file. Pass a writable output path." >&2
        exit 1
    fi
fi

exec 3>&1
exec > "$OUT" 2>&1

find_cmd() {
    _name=$1
    _p=$(command -v "$_name" 2>/dev/null)
    if [ -n "$_p" ]; then
        printf '%s\n' "$_p"
        return 0
    fi
    for _p in "/usr/syno/bin/$_name" "/usr/syno/sbin/$_name" "/usr/bin/$_name" "/usr/sbin/$_name" "/bin/$_name" "/sbin/$_name"; do
        if [ -x "$_p" ]; then
            printf '%s\n' "$_p"
            return 0
        fi
    done
    return 1
}

TIMEOUT=$(find_cmd timeout 2>/dev/null)
SMARTCTL=$(find_cmd smartctl 2>/dev/null)
NVME=$(find_cmd nvme 2>/dev/null)
SENSORS=$(find_cmd sensors 2>/dev/null)
SG_INQ=$(find_cmd sg_inq 2>/dev/null)
SG_SES=$(find_cmd sg_ses 2>/dev/null)
SG_MAP=$(find_cmd sg_map 2>/dev/null)
LSSCSI=$(find_cmd lsscsi 2>/dev/null)
LSPCI=$(find_cmd lspci 2>/dev/null)
DMIDECODE=$(find_cmd dmidecode 2>/dev/null)
SYNODISK=$(find_cmd synodisk 2>/dev/null)
IPMITOOL=$(find_cmd ipmitool 2>/dev/null)
DECODE_DIMMS=$(find_cmd decode-dimms 2>/dev/null)
I2CDETECT=$(find_cmd i2cdetect 2>/dev/null)
PYTHON3=$(find_cmd python3 2>/dev/null)
PYTHON=$(find_cmd python 2>/dev/null)

section() {
    printf '\n\n================================================================\n'
    printf '%s\n' "$1"
    printf '================================================================\n'
}

run() {
    printf '\n$'
    for _arg in "$@"; do printf ' %s' "$_arg"; done
    printf '\n'
    if [ -n "$TIMEOUT" ]; then
        "$TIMEOUT" 15 "$@" 2>&1
        _rc=$?
    else
        "$@" 2>&1
        _rc=$?
    fi
    printf '[exit_code=%s]\n' "$_rc"
    return 0
}

show_file() {
    _f=$1
    if [ -r "$_f" ]; then
        printf '\n--- %s ---\n' "$_f"
        cat "$_f" 2>&1
    fi
}

printf 'SynoThermal Hardware Sensor Discovery\n'
printf 'Generated: %s\n' "$(date 2>/dev/null)"
printf 'Report: %s\n' "$OUT"
printf 'Mode: READ-ONLY discovery; no module loading, PWM writes, SMART tests, or configuration changes.\n'
printf 'Run as root for the broadest visibility.\n'

section '1. SYSTEM / DSM IDENTITY'
run uname -a
run hostname
run id
show_file /etc.defaults/VERSION
show_file /etc/VERSION
show_file /proc/cmdline
printf '\nCPU model (from /proc/cpuinfo):\n'
grep -m 8 -E '^(vendor_id|model name|cpu family|model|stepping)[[:space:]]*:' /proc/cpuinfo 2>/dev/null || true

section '2. AVAILABLE SENSOR / STORAGE COMMANDS'
for _c in sensors smartctl nvme sg_inq sg_ses sg_map lsscsi lspci dmidecode synodisk ipmitool decode-dimms i2cdetect python python3 timeout; do
    _p=$(find_cmd "$_c" 2>/dev/null)
    if [ -n "$_p" ]; then printf '%-16s %s\n' "$_c" "$_p"; else printf '%-16s %s\n' "$_c" 'NOT FOUND'; fi
done

section '3. KERNEL MODULES / DRIVER VISIBILITY'
if [ -r /proc/modules ]; then
    grep -iE '(^| )(coretemp|k10temp|nct|it87|w836|hwmon|mpt2sas|mpt3sas|nvme|jc42|lm75|i2c)' /proc/modules 2>/dev/null || echo 'No matching loaded modules found in /proc/modules.'
fi
printf '\nPCI devices (if lspci is available):\n'
if [ -n "$LSPCI" ]; then run "$LSPCI" -nn; else echo 'lspci not found.'; fi

section '4. GENERIC HWMON: TEMPERATURE / FAN RPM / PWM'
if [ -d /sys/class/hwmon ]; then
    _found_hwmon=0
    for _hw in /sys/class/hwmon/hwmon*; do
        [ -d "$_hw" ] || continue
        _found_hwmon=1
        _name=$(cat "$_hw/name" 2>/dev/null)
        _real=$(readlink -f "$_hw" 2>/dev/null)
        printf '\n[HWMON] path=%s realpath=%s name=%s\n' "$_hw" "${_real:-unknown}" "${_name:-unknown}"

        for _f in "$_hw"/temp*_input; do
            [ -r "$_f" ] || continue
            _raw=$(cat "$_f" 2>/dev/null)
            _base=${_f%_input}
            _label=$(cat "${_base}_label" 2>/dev/null)
            _max=$(cat "${_base}_max" 2>/dev/null)
            _crit=$(cat "${_base}_crit" 2>/dev/null)
            case "$_raw" in
                ''|*[!0-9-]*) _celsius='not-numeric' ;;
                *) _celsius=$(awk -v v="$_raw" 'BEGIN { printf "%.3f", v/1000 }' 2>/dev/null) ;;
            esac
            printf '  command: cat %s\n' "$_f"
            printf '  TEMP file=%s label=%s raw=%s Celsius=%s max_raw=%s crit_raw=%s\n' "${_f##*/}" "${_label:-unlabelled}" "$_raw" "$_celsius" "${_max:-NA}" "${_crit:-NA}"
        done

        for _f in "$_hw"/fan*_input; do
            [ -r "$_f" ] || continue
            _raw=$(cat "$_f" 2>/dev/null)
            _base=${_f%_input}
            _label=$(cat "${_base}_label" 2>/dev/null)
            printf '  command: cat %s\n' "$_f"
            printf '  FAN  file=%s label=%s RPM=%s\n' "${_f##*/}" "${_label:-unlabelled}" "$_raw"
        done

        for _f in "$_hw"/pwm[0-9]*; do
            [ -f "$_f" ] || continue
            _bn=${_f##*/}
            case "$_bn" in *_*) continue ;; esac
            _raw=$(cat "$_f" 2>/dev/null)
            _enable=$(cat "${_f}_enable" 2>/dev/null)
            printf '  command: cat %s\n' "$_f"
            printf '  PWM  file=%s raw=%s enable=%s\n' "$_bn" "$_raw" "${_enable:-NA}"
        done
    done
    [ "$_found_hwmon" -eq 1 ] || echo 'No hwmon devices found.'
else
    echo '/sys/class/hwmon does not exist.'
fi

section '5. LINUX THERMAL ZONES'
_found_tz=0
for _tz in /sys/class/thermal/thermal_zone*; do
    [ -d "$_tz" ] || continue
    _found_tz=1
    _type=$(cat "$_tz/type" 2>/dev/null)
    _temp=$(cat "$_tz/temp" 2>/dev/null)
    case "$_temp" in
        ''|*[!0-9-]*) _c='not-numeric' ;;
        *) _c=$(awk -v v="$_temp" 'BEGIN { printf "%.3f", v/1000 }' 2>/dev/null) ;;
    esac
    printf 'command: cat %s/type %s/temp\n' "$_tz" "$_tz"
    printf '%s type=%s raw=%s Celsius=%s\n' "$_tz" "${_type:-unknown}" "${_temp:-NA}" "$_c"
done
[ "$_found_tz" -eq 1 ] || echo 'No thermal zones found.'

section '6. SENSORS COMMAND OUTPUT'
if [ -n "$SENSORS" ]; then
    run "$SENSORS" -A
else
    echo 'lm-sensors (sensors) command not found; sysfs hwmon results above are still collected.'
fi

section '7. CPU / MAINBOARD / MEMORY INFORMATION'
if [ -n "$DMIDECODE" ]; then
    echo 'DMI type 2=Baseboard, 4=Processor, 17=Memory Device. Serial/asset fields are redacted.'
    _dmi_out=$($DMIDECODE -t 2,4,17 2>&1)
    _dmi_rc=$?
    printf '%s\n' "$_dmi_out" | awk '{ if ($0 ~ /^[[:space:]]*(Serial Number|Asset Tag|UUID):/) sub(/:.*/, ": [REDACTED]"); print }'
    printf '[exit_code=%s]\n' "$_dmi_rc"
else
    echo 'dmidecode not found; cannot enumerate DMI baseboard/CPU/DIMM information.'
fi

printf '\nI2C adapter list (list only; no bus scan):\n'
if [ -r /sys/class/i2c-dev ]; then
    for _i in /sys/class/i2c-dev/i2c-*; do
        [ -e "$_i" ] || continue
        printf '%s name=%s\n' "$_i" "$(cat "$_i/name" 2>/dev/null)"
    done
else
    echo '/sys/class/i2c-dev not present.'
fi
printf '\nI2C device names (if exposed by kernel):\n'
for _i in /sys/bus/i2c/devices/*; do
    [ -d "$_i" ] || continue
    _n=$(cat "$_i/name" 2>/dev/null)
    [ -n "$_n" ] && printf '%s name=%s\n' "$_i" "$_n"
done
if [ -n "$DECODE_DIMMS" ]; then
    echo '\nSPD decode utility detected. It may access DIMM SPD EEPROMs; output is informational only.'
    _dimm_out=$($DECODE_DIMMS 2>&1)
    _dimm_rc=$?
    printf '%s\n' "$_dimm_out" | awk '{ if (tolower($0) ~ /serial number/) sub(/:.*/, ": [REDACTED]"); print }'
    printf '[exit_code=%s]\n' "$_dimm_rc"
else
    echo 'decode-dimms not found. DIMM temperature is not assumed to be available merely because SPD data exists.'
fi
if [ -n "$IPMITOOL" ]; then
    echo '\nIPMI temperature sensors (only if a BMC/IPMI interface exists):'
    run "$IPMITOOL" sdr type Temperature
else
    echo 'ipmitool not found; no IPMI sensor query performed.'
fi

section '8. STORAGE DEVICE INVENTORY / DSM DISK MAPPING'
if [ -n "$SYNODISK" ]; then
    run "$SYNODISK" --enum
else
    echo 'synodisk command not found.'
fi
printf '\nDevice nodes (whole-disk names only where possible):\n'
for _d in /dev/sata[0-9]* /dev/nvme[0-9]*n[0-9] /dev/sd[a-z]; do
    [ -e "$_d" ] || continue
    _bn=${_d##*/}
    case "$_bn" in
        *p[0-9]*) continue ;;
    esac
    printf '%s -> %s\n' "$_d" "$(readlink -f "$_d" 2>/dev/null)"
done
if [ -n "$LSSCSI" ]; then
    printf '\nSCSI topology (including generic device mapping):\n'
    run "$LSSCSI" -g
fi
if [ -n "$SG_MAP" ]; then
    printf '\nsg device map:\n'
    run "$SG_MAP" -i
fi
if [ -n "$SMARTCTL" ]; then
    printf '\nSMART temperature attributes for DSM /dev/sataN devices. -n standby asks smartctl not to wake ATA disks in standby.\n'
    _smart_found=0
    for _d in /dev/sata[0-9]*; do
        [ -e "$_d" ] || continue
        _bn=${_d##*/}
        case "$_bn" in *p[0-9]*) continue ;; esac
        _smart_found=1
        echo "\n### $_d"
        run "$SMARTCTL" -n standby -A -d sat "$_d"
    done
    [ "$_smart_found" -eq 1 ] || echo 'No /dev/sataN whole-disk nodes found for SMART query.'
else
    echo 'smartctl not found; no SMART queries performed.'
fi

section '9. NVME / M.2 / U.2 DEVICE TEMPERATURE'
_nvme_found=0
for _d in /dev/nvme[0-9]*; do
    [ -e "$_d" ] || continue
    _bn=${_d##*/}
    case "$_bn" in
        nvme[0-9]*)
            case "$_bn" in *n[0-9]*) continue ;; esac
            _nvme_found=1
            printf '\nNVMe controller: %s\n' "$_d"
            if [ -n "$NVME" ]; then run "$NVME" smart-log "$_d"; fi
            if [ -n "$SMARTCTL" ]; then run "$SMARTCTL" -a "$_d"; fi
            ;;
    esac
done
[ "$_nvme_found" -eq 1 ] || echo 'No /dev/nvmeN controller nodes found.'

section '10. SCSI HOST / HBA DETAILS'
for _h in /sys/class/scsi_host/host*; do
    [ -d "$_h" ] || continue
    printf '\n[%s]\n' "$_h"
    for _attr in proc_name state host_busy unique_id; do
        if [ -r "$_h/$_attr" ]; then printf '  %s=%s\n' "$_attr" "$(cat "$_h/$_attr" 2>/dev/null)"; fi
    done
    for _attr in version_fw version_bios version_nvdata version_product version_protocol host_sas_address; do
        if [ -r "$_h/device/$_attr" ]; then printf '  %s=%s\n' "$_attr" "$(cat "$_h/device/$_attr" 2>/dev/null)"; fi
    done
done
printf '\nMPT control device nodes:\n'
_mpt_found=0
for _d in /dev/mpt*; do
    [ -e "$_d" ] || continue
    _mpt_found=1
    ls -l "$_d" 2>&1
done
[ "$_mpt_found" -eq 1 ] || echo 'No /dev/mpt* device nodes found.'

# A previous read-only MPI IO Unit Page 7 probe used this path on this host.
# Run it only if it is still present; otherwise simply record that it is absent.
if [ -r /tmp/hba_temp.py ]; then
    echo '\nExisting /tmp/hba_temp.py probe found (previously used for LSI MPI IO Unit Page 7 temperature).'
    if [ -n "$PYTHON3" ]; then run "$PYTHON3" /tmp/hba_temp.py; elif [ -n "$PYTHON" ]; then run "$PYTHON" /tmp/hba_temp.py; else echo 'Python interpreter not found; probe not run.'; fi
else
    echo '\n/tmp/hba_temp.py not found. HBA temperature via MPI IO Unit Page 7 requires the dedicated probe; no guessed ioctl command is issued.'
fi

section '11. SAS EXPANDER / BACKPLANE SES SENSORS'
printf 'Linux enclosure class entries:\n'
_enclosure_found=0
for _e in /sys/class/enclosure/*; do
    [ -d "$_e" ] || continue
    _enclosure_found=1
    printf '\n[%s]\n' "$_e"
    for _a in /sys/class/enclosure/"${_e##*/}"/*; do
        [ -f "$_a" ] || continue
        _bn=${_a##*/}
        case "$_bn" in
            status|slot|power_status|locate|fault|active|device|type|id)
                printf '  %s=%s\n' "$_bn" "$(cat "$_a" 2>/dev/null)"
                ;;
        esac
    done
done
[ "$_enclosure_found" -eq 1 ] || echo 'No /sys/class/enclosure entries found.'

if [ -n "$SG_INQ" ]; then
    for _sg in /dev/sg[0-9]*; do
        [ -e "$_sg" ] || continue
        _inq=$($SG_INQ "$_sg" 2>&1)
        _inq_rc=$?
        printf '\n$ %s %s\n%s\n[exit_code=%s]\n' "$SG_INQ" "$_sg" "$_inq" "$_inq_rc"
        if printf '%s\n' "$_inq" | grep -qi 'enclosure'; then
            echo "Detected enclosure-related SCSI generic device: $_sg"
            if [ -n "$SG_SES" ]; then
                run "$SG_SES" --page=0x02 "$_sg"
                run "$SG_SES" --page=0x07 "$_sg"
                run "$SG_SES" --page=0x0a "$_sg"
            fi
        fi
    done
else
    echo 'sg_inq not found; cannot identify SES enclosure devices by inquiry.'
    if [ -n "$SG_SES" ]; then
        echo 'sg_ses exists; attempting SES pages on visible /dev/sgN nodes.'
        for _sg in /dev/sg[0-9]*; do
            [ -e "$_sg" ] || continue
            run "$SG_SES" --page=0x02 "$_sg"
            run "$SG_SES" --page=0x07 "$_sg"
            run "$SG_SES" --page=0x0a "$_sg"
        done
    fi
fi

section '12. END OF REPORT / COLLECTION NOTES'
cat <<'NOTES'
This report is a discovery snapshot, not a guarantee that every listed sensor is physically meaningful.

Interpretation reminders:
- hwmon temp*_input values are usually millidegrees Celsius; labels and chip names matter.
- fan*_input is usually RPM. pwm* values are usually 0..255; pwm*_enable describes control mode.
- SMART temperature fields are device-specific. Some drives expose more than one temperature attribute.
- NVMe SMART temperature is normally reported in Celsius, sometimes with additional sensor readings.
- SES temperature/cooling elements depend on what the expander/backplane firmware actually reports.
- DIMM SPD information does not imply that DIMM temperature is readable. A DIMM temperature sensor and a supported kernel driver are both needed.
- HBA temperature on this host was previously read through LSI MPI IO Unit Page 7; this script runs the existing /tmp/hba_temp.py only if present.
- No module was loaded and no PWM or fan setting was changed by this script.
NOTES

exec 1>&3 2>&1
printf 'Audit complete. Report saved to:\n%s\n' "$OUT"
printf 'Please send this report back for sensor-source classification and the prototype capability matrix.\n'
exit 0