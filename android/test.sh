#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
api="$1"
[[ "$api" = 35 || "$api" = 36 ]]
export PATH="$ANDROID_HOME/emulator:$ANDROID_HOME/platform-tools:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
image="system-images;android-$api;default;x86_64"
sdkmanager --install "$image" "emulator" "platforms;android-35" "build-tools;35.0.0" </dev/null
bash editor/build.sh "$PWD/editor"
grep '^Pkg.Revision' "$ANDROID_HOME/system-images/android-$api/default/x86_64/source.properties"
export ANDROID_USER_HOME="$RUNNER_TEMP/webview-user"
export ANDROID_AVD_HOME="$ANDROID_USER_HOME/avd"
mkdir -p "$ANDROID_AVD_HOME"
avdmanager create avd -n webview -k "$image" -p "$ANDROID_AVD_HOME/webview.avd" --device pixel_5 <<<no
test -s "$ANDROID_AVD_HOME/webview.avd/config.ini"
if [[ ! -s "$ANDROID_AVD_HOME/webview.ini" ]]; then
  printf 'avd.ini.encoding=UTF-8\npath=%s/webview.avd\ntarget=android-%s\n' "$ANDROID_AVD_HOME" "$api" > "$ANDROID_AVD_HOME/webview.ini"
fi
emulator -list-avds | grep -x webview
if [[ ! -w /dev/kvm ]]; then
  sudo setfacl -m "u:$(id -un):rw" /dev/kvm
fi
emulator -accel-check
emulator -avd webview -no-window -no-audio -no-metrics -no-snapshot -gpu swiftshader_indirect \
    -no-boot-anim -memory 3072 -cores 2 -skin 720x1280 -accel on -port 5580 > "$RUNNER_TEMP/emulator.log" 2>&1 &
pid=$!
device=(adb -s emulator-5580)
cleanup() {
  status=$?
  if [[ $status -ne 0 ]]; then
    tail -30 "$RUNNER_TEMP/emulator.log"
  fi
  timeout 10 "${device[@]}" emu kill || true
  # Some emulator versions acknowledge "emu kill" but never exit.
  # Give this job's child time to stop before reaping it. Keep the test status.
  if ! timeout 20 tail --pid="$pid" -f /dev/null; then
    echo "Emulator still running after shutdown, stopping this test instance"
    kill -KILL "$pid" 2>/dev/null || true
  fi
  wait "$pid" || true
  return "$status"
}
trap cleanup EXIT
until [[ "$("${device[@]}" get-state 2>/dev/null)" = device ]]; do
  kill -0 "$pid"
  (( SECONDS < 300 ))
  sleep 2
done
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
# This is a fresh CI-only AVD. Home animations can exceed the editor's 650 ms
# debounce, missing the pending-edit case even if both writes succeed.
for key in window_animation_scale transition_animation_scale animator_duration_scale; do
  "${device[@]}" shell settings put global "$key" 0
  [[ "$("${device[@]}" shell settings get global "$key" | tr -d '\r')" = 0 ]]
done
# Use the disposable runner's window state to diagnose system overlays.
# Capture only the active component, without dumping any UI text.
export EDITOR_CI_FOCUS=1
python3 editor/run.py --serial emulator-5580 editor/fixture.apk --scenario inspect
# Clipboard tests are confined to this newly-created, disposable AVD.
python3 editor/run.py --serial emulator-5580 editor/fixture.apk --scenario clipboard --disposable-clipboard
for scenario in ime-stop ime-cancel ime merge-stall merge quota-close quota-retry background; do
  echo "Testing $scenario"
  python3 editor/run.py --serial emulator-5580 editor/fixture.apk --scenario "$scenario"
done
