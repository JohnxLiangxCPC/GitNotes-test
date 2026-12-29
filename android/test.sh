#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
api="$1"
[[ "$api" = 35 || "$api" = 36 ]]
export PATH="$ANDROID_HOME/emulator:$ANDROID_HOME/platform-tools:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
tag=google_apis_ps16k
if [[ "$api" = 35 ]]; then tag=google_apis; fi
image="system-images;android-$api;$tag;x86_64"
sdkmanager --install "$image" "emulator" "platforms;android-35" "build-tools;35.0.0" </dev/null
export NDK_HOME="$(find "$ANDROID_HOME/ndk" -mindepth 1 -maxdepth 1 -type d | sort -V | tail -1)"
test -d "$NDK_HOME/toolchains"
rustup target add x86_64-linux-android
rustc -V
grep '^Pkg.Revision' "$NDK_HOME/source.properties"
bash android/build.sh
grep '^Pkg.Revision' "$ANDROID_HOME/system-images/android-$api/$tag/x86_64/source.properties"
export ANDROID_USER_HOME="$RUNNER_TEMP/storage-user"
export ANDROID_AVD_HOME="$ANDROID_USER_HOME/avd"
mkdir -p "$ANDROID_AVD_HOME"
avdmanager create avd -n storage -k "$image" -p "$ANDROID_AVD_HOME/storage.avd" --device pixel_5 <<<no
test -s "$ANDROID_AVD_HOME/storage.avd/config.ini"
if [[ ! -s "$ANDROID_AVD_HOME/storage.ini" ]]; then
  printf 'avd.ini.encoding=UTF-8\npath=%s/storage.avd\ntarget=android-%s\n' "$ANDROID_AVD_HOME" "$api" > "$ANDROID_AVD_HOME/storage.ini"
fi
emulator -list-avds | grep -x storage
if [[ ! -w /dev/kvm ]]; then
  sudo setfacl -m "u:$(id -un):rw" /dev/kvm
fi
emulator -accel-check
emulator -avd storage -no-window -no-audio -no-metrics -no-snapshot -gpu swiftshader_indirect \
    -no-boot-anim -memory 4096 -cores 2 -skin 720x1280 -accel on -port 5580 > "$RUNNER_TEMP/emulator.log" 2>&1 &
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
"${device[@]}" shell input keyevent 82
# Wait for first-boot configuration changes and WebView provider preparation.
sleep 25
if ! python3 android/run.py "$api" "$RUNNER_TEMP/probe.apk"; then
  if [[ "$api" = 36 ]]; then
    timeout 15 "${device[@]}" shell dumpsys activity exit-info dev.note.storageprobe | head -50 || true
  fi
  "${device[@]}" logcat -d -s AndroidRuntime:E libc:F DEBUG:F | tail -60
  exit 1
fi
