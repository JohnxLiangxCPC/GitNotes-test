#!/usr/bin/env bash
set -euo pipefail
xcodebuild -version
if ! command -v xcodegen >/dev/null; then
    curl --retry 3 -fsSL https://github.com/yonaskolb/XcodeGen/releases/download/2.49.1/xcodegen.zip -o "$RUNNER_TEMP/gen.zip"
    echo "85a9fc411a8d0c1679093b9cd56f6cc4d6b360758eb8a0819cc730e10730f63b  $RUNNER_TEMP/gen.zip" | shasum -a 256 -c -
    unzip -qo "$RUNNER_TEMP/gen.zip" -d "$RUNNER_TEMP/gen"
    gen=$(find "$RUNNER_TEMP/gen" -type f -name xcodegen -print -quit)
    test -x "$gen"
    export PATH="$(dirname "$gen"):$PATH"
    xcodegen --version || brew install xcodegen
fi
case "$(uname -m)" in
  arm64) target=aarch64-sim; rust=aarch64-apple-ios-sim; folder=arm64-sim ;;
  x86_64) target=x86_64; rust=x86_64-apple-ios; folder=x86_64 ;;
  *) exit 1 ;;
esac
rustup target add "$rust"
npm install --no-audit --no-fund @tauri-apps/cli@2.13.1
npm run tauri -- ios init --ci --skip-targets-install
(
  cd src-tauri/gen/apple
  sed -i '' '/- sdk: CoreGraphics.framework/a\
      - sdk: libz.tbd\
      - sdk: libiconv.tbd
' project.yml
  xcodegen generate
  pod install
)
npm run tauri -- ios build --ci --target "$target" --no-sign -- --locked
app="src-tauri/gen/apple/build/$folder/Simulator Probe.app"
plutil -p "$app/Info.plist"
xcrun vtool -show-build "$app/Simulator Probe"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
python3 -B launch.py "$app"
