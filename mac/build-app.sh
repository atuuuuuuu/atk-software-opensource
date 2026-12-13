#!/bin/sh
# Build ATK.app (release, ad-hoc signed) into mac/build/.
set -e
cd "$(dirname "$0")"
./sync-spec.sh
arch="--arch arm64 --arch x86_64"   # universal: Apple silicon and Intel
swift build -c release $arch
bin=$(swift build -c release $arch --show-bin-path)
app=build/ATK.app
rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cp "$bin/ATK" "$app/Contents/MacOS/ATK"
cp -R "$bin/ATK_ATKCore.bundle" "$app/Contents/Resources/"

# App icon from icon.png, padded to the macOS icon grid (824 of 1024).
set_dir=build/AppIcon.iconset
rm -rf "$set_dir"; mkdir -p "$set_dir"
sips --padToHeightWidth 636 636 icon.png --out build/icon-padded.png >/dev/null
for s in 16 32 128 256 512; do
  sips -z $s $s build/icon-padded.png --out "$set_dir/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) build/icon-padded.png --out "$set_dir/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$set_dir" -o "$app/Contents/Resources/AppIcon.icns"
cat > "$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>ATK</string>
  <key>CFBundleDisplayName</key><string>ATK</string>
  <key>CFBundleIdentifier</key><string>io.github.atuuuuuuu.atk</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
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
