#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ -s mac/viewer.der ]] || { echo 'mac/viewer.der が必要です。README.md の手順で取得してください。' >&2; exit 1; }
openssl x509 -inform DER -in mac/viewer.der -noout -checkend 0
app="stage/OpenSCAP Viewer.app"
res="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$res" qa
cp mac/Info.plist "$app/Contents/"
cp mac/{viewer.html,viewer.der,Audit.icns} "$res/"
swiftc -module-cache-path "$PWD/qa/cache" -O mac/Main.swift -o "$app/Contents/MacOS/ScapViewer"
plutil -lint "$app/Contents/Info.plist"
codesign --force --sign - "$app"
codesign --verify --strict --deep "$app"
