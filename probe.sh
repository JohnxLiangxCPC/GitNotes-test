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
rustup target add aarch64-apple-ios-sim
npm install -g pnpm@11.25.0
pnpm add -D @tauri-apps/cli@2.13.1
pnpm tauri ios init --ci --skip-targets-install
grep -E 'libz.tbd|libiconv.tbd' src-tauri/gen/apple/*.xcodeproj/project.pbxproj
pnpm tauri ios build --ci --target aarch64-sim --no-sign -- --locked
app="src-tauri/gen/apple/build/arm64-sim/Simulator Probe.app"
plutil -p "$app/Info.plist"
xcrun otool -hvl "$app/Simulator Probe" | grep -A5 'LC_BUILD_VERSION'
xcrun otool -L "$app/Simulator Probe" | grep -E 'libz\.|libiconv\.'
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
python3 -B launch.py "$app"
