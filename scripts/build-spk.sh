#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
INFO_FILE="$ROOT/packaging/INFO"
HBA_PROBE="$ROOT/tools/hardware-audit/hba_mpi_temp_probe.py"
HBA_PROBE_SHA256=$(sha256sum "$HBA_PROBE" | awk '{print $1}')
VERSION=$(sed -n 's/^version="\([^"]*\)"/\1/p' "$INFO_FILE")
[ -n "$VERSION" ] || { echo "Cannot read package version from $INFO_FILE" >&2; exit 1; }

OUT=${1:-"$ROOT/dist/SynoThermal-${VERSION}-noarch.spk"}
OUT_DIR=$(dirname "$OUT")
mkdir -p "$OUT_DIR"
TMP=$(mktemp -d "${TMPDIR:-/tmp}/synothermal-spk.XXXXXX")
trap 'rm -rf "$TMP"' EXIT HUP INT TERM

SPK_DIR="$TMP/spk"
PKG_ROOT="$TMP/package"
mkdir -p "$SPK_DIR/scripts" "$SPK_DIR/conf" "$PKG_ROOT/www" "$PKG_ROOT/port_conf" "$PKG_ROOT/tools/hardware-audit"

cp "$INFO_FILE" "$SPK_DIR/INFO"
cp "$ROOT/packaging/conf/privilege" "$SPK_DIR/conf/privilege"
cp "$ROOT/packaging/conf/resource" "$SPK_DIR/conf/resource"
cp "$ROOT/packaging/port_conf/SynoThermal.sc" "$PKG_ROOT/port_conf/SynoThermal.sc"
cp "$ROOT/LICENSE" "$SPK_DIR/LICENSE"
cp "$ROOT/packaging/scripts/start-stop-status" "$SPK_DIR/scripts/start-stop-status"
sed "s/__HBA_PROBE_SHA256__/$HBA_PROBE_SHA256/g" "$ROOT/packaging/scripts/postinst" > "$SPK_DIR/scripts/postinst"
cp "$ROOT/packaging/scripts/preupgrade" "$SPK_DIR/scripts/preupgrade"
sed "s/__HBA_PROBE_SHA256__/$HBA_PROBE_SHA256/g" "$ROOT/packaging/scripts/postupgrade" > "$SPK_DIR/scripts/postupgrade"
cp "$ROOT/packaging/scripts/postuninst" "$SPK_DIR/scripts/postuninst"
cp "$ROOT/src/"*.py "$PKG_ROOT/"
cp "$ROOT/web/"* "$PKG_ROOT/www/"
cp "$ROOT/tools/hardware-audit/hba_mpi_temp_probe.py" "$PKG_ROOT/tools/hardware-audit/"

chmod 755 "$SPK_DIR/scripts/"*
chmod 755 "$PKG_ROOT/"*.py
chmod 755 "$PKG_ROOT/tools" "$PKG_ROOT/tools/hardware-audit"
chmod 755 "$PKG_ROOT/tools/hardware-audit/hba_mpi_temp_probe.py"

# Use relative top-level names (no "./" prefix) and POSIX USTAR headers.
# Synology's package parser can reject GNU-format outer tar archives even
# when generic tar tools can list and extract them.
(
    cd "$PKG_ROOT"
    find . -mindepth 1 -maxdepth 1 -printf '%P\n' | LC_ALL=C sort
) > "$TMP/package-files.list"

tar --format=ustar --owner=0 --group=0 --numeric-owner \
    -czf "$SPK_DIR/package.tgz" -C "$PKG_ROOT" -T "$TMP/package-files.list"

PACKAGE_MD5=$(md5sum "$SPK_DIR/package.tgz" | awk '{print $1}')
EXTRACT_SIZE=$(du -sk "$PKG_ROOT" | awk '{print $1}')
printf 'checksum="%s"\n' "$PACKAGE_MD5" >> "$SPK_DIR/INFO"
printf 'extractsize="%s"\n' "$EXTRACT_SIZE" >> "$SPK_DIR/INFO"

# INFO is deliberately the first outer member. Avoid archiving "." so that
# paths have no leading "./" component. Use USTAR for the outer SPK too.
tar --format=ustar --owner=0 --group=0 --numeric-owner \
    -cf "$OUT" -C "$SPK_DIR" INFO package.tgz scripts conf LICENSE

echo "Built: $OUT"
echo "Package version: $VERSION"
echo "Package payload MD5: $PACKAGE_MD5"
echo "Package extract size: ${EXTRACT_SIZE} KiB"
echo "Outer and inner tar format: POSIX USTAR"
echo "Architecture: noarch (Python 3 runtime required)"
