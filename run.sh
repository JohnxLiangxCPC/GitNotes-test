#!/usr/bin/env bash
set -euo pipefail
xcodebuild -version
command -v xcodegen >/dev/null || brew install xcodegen
case "$(uname -m)" in
    arm64) target=aarch64-apple-ios-sim ;;
    x86_64) target=x86_64-apple-ios ;;
    *) exit 1 ;;
esac
echo "Simulator Rust target $target"
rustup target add "$target" aarch64-apple-ios
export IPHONEOS_DEPLOYMENT_TARGET=15.4
cargo test --locked --lib
cargo build --locked --target aarch64-apple-ios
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
xcrun simctl bootstatus "$udid" -b
build=(xcodebuild -project ImportCheck.xcodeproj -scheme ImportCheck -destination "platform=iOS Simulator,id=$udid" -derivedDataPath "$RUNNER_TEMP/build" -parallel-testing-enabled NO)
"${build[@]}" build-for-testing -quiet
app="$RUNNER_TEMP/build/Build/Products/Debug-iphonesimulator/Picker.app"
codesign --verify --strict "$app"
xcrun simctl install "$udid" "$app"
result=0
"${build[@]}" test-without-building || result=1
root=$(xcrun simctl get_app_container "$udid" org.example.Picker data)
source=$(xcrun simctl get_app_container "$udid" org.example.NoteSource data)
python3 - "$root" "$source" <<'PY'
import hashlib,re,sys
from pathlib import Path
app,source=map(Path,sys.argv[1:])
event=(app/"Documents/events").read_text()
print(event)
assert re.fullmatch(r'start [0-9]+\nopen 0 (tmp|documents)\nopen 1 (tmp|documents)\n',event)
for path in [app/"Documents/Inbox",app/"tmp/org.example.Picker-Inbox"]:
    assert not path.exists() or not list(path.iterdir())
for filename,text in [("中文 #1.md","\ufeff# 中文 📝  \r\n第二行\r\n"),("筆記 #2.markdown","# 筆記2\n\n🚲\n")]:
    data=(source/"Documents"/filename).read_bytes()
    assert data==text.encode()
    print("ORIGINAL",hashlib.sha256(data).hexdigest())
PY
exit "$result"
