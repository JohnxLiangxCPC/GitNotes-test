#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
api="$1"
[[ "$api" = 35 || "$api" = 36 ]]
export PATH="$ANDROID_HOME/emulator:$ANDROID_HOME/platform-tools:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
image="system-images;android-$api;default;x86_64"
sdkmanager --install "$image" "emulator" "platforms;android-35" "build-tools;35.0.0" </dev/null
assets="$RUNNER_TEMP/editor"
python3 editor/prepare.py "$assets"
bash editor/build.sh "$assets"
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
# Do not start an input connection while the fresh AVD is still processing
# boot broadcasts and animating the transition from the lock screen.
timeout 90 "${device[@]}" shell am wait-for-broadcast-idle
for key in window_animation_scale transition_animation_scale animator_duration_scale; do
  "${device[@]}" shell settings put global "$key" 0
  [[ "$("${device[@]}" shell settings get global "$key" | tr -d '\r')" = 0 ]]
done
export EDITOR_CI_FOCUS=1
failed=0
# Each case verifies a fresh install. Keep reporting independent cases if one fails.
for scenario in ime-focus ime-home ime-resume-cancel merge-ime-home field-actions wrapped \
                hidden-input-undo hidden-input-redo hidden-textarea-undo hidden-textarea-redo \
                large-100000 large-1000000 large-10000000 dismiss-escape dismiss-button; do
  python3 editor/run.py --serial emulator-5580 "$assets/fixture.apk" --scenario "$scenario" || failed=1
done
exit "$failed"
