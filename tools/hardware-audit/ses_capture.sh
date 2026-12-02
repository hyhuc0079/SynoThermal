#!/bin/sh
# Read-only SES diagnostic-page capture for DSM/Linux.
# Uses RECEIVE DIAGNOSTIC RESULTS (0x1c); does not send SEND DIAGNOSTIC.
set -u
umask 077

OUT="./SynoThermal-SES-Audit.txt"
if [ "$#" -ge 1 ]; then
    OUT=$1
fi

SG_RAW=$(command -v sg_raw 2>/dev/null || true)
if [ -z "$SG_RAW" ]; then
    echo "ERROR: sg_raw is not installed or not in PATH." >&2
    exit 127
fi

if ! : > "$OUT" 2>/dev/null; then
    echo "ERROR: cannot create output file: $OUT" >&2
    exit 1
fi

exec 3>&1
exec > "$OUT" 2>&1

echo "SynoThermal SES Read-Only Capture"
echo "Generated: $(date 2>/dev/null)"
echo "Command: sg_raw -r 4096 DEVICE 1c 01 PAGE 10 00 00"
echo "Only SCSI peripheral type 13 devices are queried."

FOUND=0
for SYSDEV in /sys/class/scsi_generic/sg*; do
    [ -r "$SYSDEV/device/type" ] || continue
    TYPE=$(cat "$SYSDEV/device/type" 2>/dev/null)
    [ "$TYPE" = "13" ] || continue

    FOUND=1
    SGDEV="/dev/$(basename "$SYSDEV")"

    echo
    echo "========== $SGDEV =========="
    for ATTR in vendor model rev type; do
        if [ -r "$SYSDEV/device/$ATTR" ]; then
            echo "$ATTR: $(cat "$SYSDEV/device/$ATTR" 2>/dev/null)"
        fi
    done

    for PAGE in 00 01 02 07 0a; do
        echo
        echo "========== SES PAGE 0x$PAGE =========="
        "$SG_RAW" -r 4096 "$SGDEV" 1c 01 "$PAGE" 10 00 00
        RC=$?
        echo "[exit_code=$RC]"
    done
done

if [ "$FOUND" -eq 0 ]; then
    echo "No SCSI generic enclosure-services device (type 13) found."
fi

exec 1>&3 2>&1
echo "SES capture saved to: $OUT"
if [ "$FOUND" -eq 0 ]; then
    exit 1
fi
exit 0
