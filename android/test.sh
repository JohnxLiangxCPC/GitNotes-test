#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
api="$1"
[[ "$api" = 35 || "$api" = 36 ]]
export PATH="$ANDROID_HOME/emulator:$ANDROID_HOME/platform-tools:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
image="system-images;android-$api;default;x86_64"
sdkmanager --install "$image" "emulator" </dev/null
grep '^Pkg.Revision' "$ANDROID_HOME/system-images/android-$api/default/x86_64/source.properties"
avdmanager create avd -n webview -k "$image" --device pixel_5 <<<no
if [[ ! -w /dev/kvm ]]; then
  sudo setfacl -m "u:$(id -un):rw" /dev/kvm
fi
emulator -accel-check
emulator -avd webview -no-window -no-audio -no-metrics -no-snapshot -gpu swiftshader_indirect \
    -no-boot-anim -accel on -port 5580 > "$RUNNER_TEMP/emulator.log" 2>&1 &
pid=$!
device=(adb -s emulator-5580)
cleanup() {
  status=$?
  if [[ $status -ne 0 ]]; then
    tail -30 "$RUNNER_TEMP/emulator.log"
  fi
  timeout 10 "${device[@]}" emu kill || true
  kill "$pid" 2>/dev/null || true
  wait "$pid" || true
}
trap cleanup EXIT
timeout 180 "${device[@]}" wait-for-device
until [[ "$("${device[@]}" shell getprop sys.boot_completed | tr -d '\r')" = 1 ]]; do
  kill -0 "$pid"
  (( SECONDS < 600 ))
  sleep 2
done
"${device[@]}" shell getprop ro.build.id
"${device[@]}" shell getprop ro.product.cpu.abi
[[ "$("${device[@]}" shell getprop ro.build.version.sdk | tr -d '\r')" = "$api" ]]
"${device[@]}" shell dumpsys webviewupdate | grep 'Current WebView package'
"${device[@]}" shell input keyevent 82
sha256sum drafts.js
python3 android_webview.py --serial emulator-5580 --recovery --timeout 120
[[ -z "$("${device[@]}" reverse --list | tr -d '\r\n')" ]]
