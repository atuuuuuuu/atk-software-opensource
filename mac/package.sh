#!/bin/sh
# Build ATK.app and pack it into mac/build/ATK.dmg for a GitHub release.
set -e
cd "$(dirname "$0")"
./build-app.sh
stage=build/dmg
rm -rf "$stage" build/ATK.dmg
mkdir -p "$stage"
cp -R build/ATK.app "$stage/"
ln -s /Applications "$stage/Applications"
hdiutil create -volname ATK -srcfolder "$stage" -format UDZO -ov build/ATK.dmg >/dev/null
rm -rf "$stage"
echo "Packed $PWD/build/ATK.dmg"
