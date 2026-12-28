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
source_app="$RUNNER_TEMP/build/Build/Products/Debug-iphonesimulator/NoteSource.app"
for key in UIFileSharingEnabled LSSupportsOpeningDocumentsInPlace; do
    /usr/libexec/PlistBuddy -c "Print :$key" "$source_app/Info.plist" | grep -x true
done
echo "Source app shares its own Documents"
xcrun simctl install "$udid" "$source_app"
printf '\xef\xbb\xbf# 中文 📝  \r\n第二行\r\n' > "$RUNNER_TEMP/expected.md"
"${build[@]}" test-without-building
# Resolve the current container after XCTest, not a path cached at installation.
root="$(xcrun simctl get_app_container "$udid" org.example.NoteSource data)"
note="$root/Documents/PickerSeed.md"
cmp "$note" "$RUNNER_TEMP/expected.md"
shasum -a 256 "$note" | cut -d' ' -f1
echo "SOURCE_INTACT $1"
cp "$RUNNER_TEMP/expected.md" "$RUNNER_TEMP/edited.md"
printf '加寫一行 / ok\r\n' >> "$RUNNER_TEMP/edited.md"
shopt -s nullglob
copies=("$root"/Documents/Picker-*.md)
[[ ${#copies[@]} == 1 ]]
cmp "${copies[0]}" "$RUNNER_TEMP/edited.md"
shasum -a 256 "${copies[0]}" | cut -d' ' -f1
echo "EXPORT_INTACT $1"
