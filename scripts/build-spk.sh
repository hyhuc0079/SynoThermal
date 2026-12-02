#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
INFO_FILE="$ROOT/packaging/INFO"
VERSION=$(sed -n 's/^version="\([^"]*\)"/\1/p' "$INFO_FILE")
[ -n "$VERSION" ] || { echo "Cannot read package version from $INFO_FILE" >&2; exit 1; }

OUT=${1:-"$ROOT/dist/SynoThermal-${VERSION}-noarch.spk"}
OUT_DIR=$(dirname "$OUT")
mkdir -p "$OUT_DIR"
TMP=$(mktemp -d "${TMPDIR:-/tmp}/synothermal-spk.XXXXXX")
trap 'rm -rf "$TMP"' EXIT HUP INT TERM

SPK_DIR="$TMP/spk"
PKG_ROOT="$TMP/package"
mkdir -p "$SPK_DIR/scripts" "$SPK_DIR/conf" "$PKG_ROOT/www" "$PKG_ROOT/port_conf"

cp "$INFO_FILE" "$SPK_DIR/INFO"
cp "$ROOT/packaging/conf/privilege" "$SPK_DIR/conf/privilege"
cp "$ROOT/packaging/conf/resource" "$SPK_DIR/conf/resource"
cp "$ROOT/packaging/port_conf/SynoThermal.sc" "$PKG_ROOT/port_conf/SynoThermal.sc"
cp "$ROOT/LICENSE" "$SPK_DIR/LICENSE"
cp "$ROOT/packaging/scripts/start-stop-status" "$SPK_DIR/scripts/start-stop-status"
cp "$ROOT/packaging/scripts/postinst" "$SPK_DIR/scripts/postinst"
cp "$ROOT/packaging/scripts/postuninst" "$SPK_DIR/scripts/postuninst"
cp "$ROOT/src/"*.py "$PKG_ROOT/"
cp "$ROOT/web/"* "$PKG_ROOT/www/"

chmod 755 "$SPK_DIR/scripts/"*
chmod 755 "$PKG_ROOT/"*.py

tar -czf "$SPK_DIR/package.tgz" -C "$PKG_ROOT" .
tar -cf "$OUT" -C "$SPK_DIR" INFO package.tgz scripts conf LICENSE

echo "Built: $OUT"
echo "Package version: $VERSION"
echo "Architecture: noarch (Python 3 runtime required)"
