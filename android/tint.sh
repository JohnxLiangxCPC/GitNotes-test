#!/usr/bin/env bash
set -euo pipefail
tools="$ANDROID_HOME/build-tools/35.0.0"
jar="$ANDROID_HOME/platforms/android-35/android.jar"
scratch="$(mktemp -d "$RUNNER_TEMP/tint.XXXXXXXX")"
mkdir "$scratch/assets"
cp android/tint.js "$scratch/assets/"
javac --release 8 -classpath "$jar" -d "$scratch" android/Tint.java
cd "$scratch"
"$tools/d8" --min-api 26 --lib "$jar" example/tint/Tint*.class
cat > AndroidManifest.xml <<'EOF'
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="example.tint">
  <uses-sdk android:minSdkVersion="26" android:targetSdkVersion="35"/>
  <application android:allowBackup="false">
    <activity android:name=".Tint" android:exported="true"/>
  </application>
</manifest>
EOF
"$tools/aapt2" link --manifest AndroidManifest.xml -A assets -I "$jar" -o unsigned.apk
zip -q unsigned.apk classes.dex
"$tools/zipalign" -f 4 unsigned.apk aligned.apk
keytool -genkeypair -keystore ephemeral.p12 -storepass android -keypass android -alias probe \
  -storetype PKCS12 -keyalg RSA -keysize 2048 -validity 1 -dname CN=Temporary
"$tools/apksigner" sign --ks ephemeral.p12 --ks-pass pass:android --out tint.apk aligned.apk
device=(adb -s emulator-5580)
"${device[@]}" install tint.apk
"${device[@]}" shell am start -W -n example.tint/.Tint
stage=keys
for i in {1..40}; do
  lines=$("${device[@]}" logcat -d -s TintCheck:I)
  if grep -Eq ' PASS | FAIL ' <<< "$lines"; then
    printf '%s\n' "$lines"
    ! grep -q ' FAIL ' <<< "$lines" || exit 1
    [[ $stage == done ]]
    grep -Eq ' PASS color-mix=(true|false) themes=2 selections=4 focus=ok wrap=ok keys=ok touch=ok' <<< "$lines"
    exit 0
  elif [[ $stage == keys ]] && grep -q ' TAB$' <<< "$lines"; then
    "${device[@]}" shell input keyevent KEYCODE_TAB KEYCODE_ENTER
    stage=touch
  elif [[ $stage == touch && $lines =~ ' TAP '([0-9]+)' '([0-9]+) ]]; then
    "${device[@]}" shell input tap "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}"
    stage=done
  fi
  sleep 1
done
printf '%s\n' "$lines"
exit 1
