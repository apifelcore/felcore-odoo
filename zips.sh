#!/usr/bin/env bash
# Genera un ZIP por versión de Odoo con los 4 módulos en la raíz: dist/felcore-odoo-19.0.zip. No publica nada.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p dist
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for v in 16 17 18 19 20; do
    zip="$PWD/dist/felcore-odoo-$v.0.zip"
    python3 build.py "$v" "$tmp/$v"
    rm -f "$zip"
    (cd "$tmp/$v" && zip -qr "$zip" .)
    echo "$zip"
done
