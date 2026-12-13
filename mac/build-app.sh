#!/bin/sh
# Build ATK.app (release, ad-hoc signed) into mac/build/.
set -e
cd "$(dirname "$0")"
./sync-spec.sh
swift build -c release
bin=$(swift build -c release --show-bin-path)
app=build/ATK.app
rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cp "$bin/ATK" "$app/Contents/MacOS/ATK"
cp -R "$bin/ATK_ATKCore.bundle" "$app/Contents/Resources/"
cat > "$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>ATK</string>
  <key>CFBundleDisplayName</key><string>ATK</string>
  <key>CFBundleIdentifier</key><string>io.github.atuuuuuuu.atk</string>
  <key>CFBundleExecutable</key><string>ATK</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.3.0</string>
  <key>CFBundleVersion</key><string>3</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
codesign --force --deep --sign - "$app"
echo "Built $PWD/$app"
