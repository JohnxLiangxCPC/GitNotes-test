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
    arm64) target=aarch64-apple-ios-sim ;;
    x86_64) target=x86_64-apple-ios ;;
    *) exit 1 ;;
esac
echo "Simulator Rust target $target"
rustup target add "$target"
export IPHONEOS_DEPLOYMENT_TARGET=15.4
cargo test --locked --lib
cargo build --locked --target "$target"
cp "target/$target/debug/libpicker_check.a" target/libpicker_check.a
xcodegen generate
sdk=$(xcrun --sdk iphonesimulator --show-sdk-version)
echo "Simulator SDK $sdk"
udid=$(xcrun simctl list devices available -j | python3 -c '
import sys,json
devices=json.load(sys.stdin)["devices"]
choices=[(tuple(map(int, k.split("iOS-")[1].split("-"))), d)
         for k,v in devices.items() if ".iOS-" in k
         for d in v if d["name"].startswith(sys.argv[1]) and d["state"]=="Shutdown"]
sdk = tuple(map(int,sys.argv[2].split(".")))
runtime,device=max((pair for pair in choices if pair[0][:2] <= sdk[:2]), key=lambda a:a[0])
print(device["name"],runtime,file=sys.stderr)
print(device["udid"])' "$1" "$sdk")
xcrun simctl boot "$udid"
trap 'xcrun simctl shutdown "$udid" || true' EXIT
xcrun simctl bootstatus "$udid" -b > "$RUNNER_TEMP/boot.log" &
boot=$!
build=(xcodebuild -project ImportCheck.xcodeproj -scheme ImportCheck -destination "platform=iOS Simulator,id=$udid" -derivedDataPath "$RUNNER_TEMP/build" -parallel-testing-enabled NO)
"${build[@]}" build-for-testing -quiet
app="$RUNNER_TEMP/build/Build/Products/Debug-iphonesimulator/Picker.app"
codesign --verify --strict "$app"
wait "$boot"
xcrun simctl install "$udid" "$app"
result=0
"${build[@]}" test-without-building || result=1
if [ "$result" != 0 ]; then
    xcrun simctl spawn "$udid" log show --last 6m --style compact --predicate 'process == "Picker"' | grep -E 'class|[Ee]xception|abort|[Ff]ault|[Ee]rror|[Aa]ssert' | tail -15 | cut -c1-220 || true
fi
root=$(xcrun simctl get_app_container "$udid" org.example.Picker data)
source=$(xcrun simctl get_app_container "$udid" org.example.NoteSource data)
python3 - "$root" "$source" <<'PY'
import hashlib,re,sys
from pathlib import Path
app,source=map(Path,sys.argv[1:])
print((source/"Documents/types").read_text())
for filename,text in [("中文 #1.md","\ufeff# 中文 📝  \r\n第二行\r\n"),("筆記 #2.markdown","# 筆記2\n\n🚲\n")]:
    data=(source/"Documents"/filename).read_bytes()
    assert data==text.encode()
    print("ORIGINAL",hashlib.sha256(data).hexdigest())
event=(app/"Documents/events").read_text()
print(event)
assert re.fullmatch(r'start [0-9]+\nloop\nready\nwindow\nopen 0 (tmp|documents)\nopen 1 (tmp|documents)\n',event)
for path in [app/"Documents/Inbox",app/"tmp/org.example.Picker-Inbox"]:
    assert not path.exists() or not list(path.iterdir())
PY
exit "$result"
