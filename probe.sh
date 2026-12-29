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
test "$(uname -m)" = x86_64
rustup target add x86_64-apple-ios
npm install --no-audit --no-fund @tauri-apps/cli@2.13.1
npx tauri ios init --ci --skip-targets-install
npx tauri ios build --ci --target x86_64 --no-sign -- --locked
app='src-tauri/gen/apple/build/x86_64/Simulator Probe.app'
plutil -p "$app/Info.plist"
xcrun vtool -show-build "$app/Simulator Probe"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
sdk=$(xcrun --sdk iphonesimulator --show-sdk-version)
for kind in iPhone iPad; do
udid=$(xcrun simctl list devices available -j | python3 -c '
import sys,json
devices=json.load(sys.stdin)["devices"]
choices=[(tuple(map(int, k.split("iOS-")[1].split("-"))), d)
         for k,v in devices.items() if ".iOS-" in k
         for d in v if d["name"].startswith(sys.argv[1]) and d["state"]=="Shutdown"]
sdk = tuple(map(int,sys.argv[2].split(".")))
runtime,device=max((pair for pair in choices if pair[0][:2] <= sdk[:2]), key=lambda a:a[0])
print(device["name"],runtime,file=sys.stderr)
print(device["udid"])' "$kind" "$sdk")
xcrun simctl boot "$udid"
trap 'xcrun simctl shutdown "$udid" || true' EXIT
xcrun simctl bootstatus "$udid" -b >/dev/null
xcrun simctl install "$udid" "$app"
marker="$(xcrun simctl get_app_container "$udid" org.example.probe data)/Documents/ready.txt"
for launch in 1 2; do
    pid=$(xcrun simctl launch "$udid" org.example.probe | awk '{print $NF}')
    test -n "$pid"
    for i in {1..60}; do
        if [[ -f "$marker" && "$(cat "$marker")" == "$pid" ]]; then break; fi
        sleep 1
    done
    test "$(cat "$marker")" = "$pid"
    echo "$kind WebView round $launch called Rust process $pid"
    xcrun simctl terminate "$udid" org.example.probe
done
xcrun simctl shutdown "$udid"
trap - EXIT
done
