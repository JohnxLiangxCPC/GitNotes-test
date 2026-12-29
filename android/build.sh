#!/usr/bin/env bash
set -euo pipefail
tools="$ANDROID_HOME/build-tools/35.0.0"
jar="$ANDROID_HOME/platforms/android-35/android.jar"
work="$(mktemp -d "$RUNNER_TEMP/build.XXXXXXXX")"
mkdir -p "$work/classes"
javac --release 8 -encoding UTF-8 -classpath "$jar" -d "$work/classes" android/Probe.java
jar cf "$work/probe.jar" -C "$work/classes" .
"$tools/d8" --lib "$jar" --min-api 30 --output "$work" "$work/probe.jar"
"$tools/aapt" package -f -A bridge/assets -M android/AndroidManifest.xml -I "$jar" -F "$work/unsigned.apk"
cd "$work"
zip -q unsigned.apk classes.dex
"$tools/zipalign" -P 16 -f 4 unsigned.apk aligned.apk
keytool -genkeypair -keystore test.p12 -storetype PKCS12 -storepass android -keypass android -alias probe -keyalg RSA -keysize 2048 -validity 2 -dname CN=Probe
"$tools/apksigner" sign --ks test.p12 --ks-pass pass:android --out "$RUNNER_TEMP/probe.apk" aligned.apk
"$tools/apksigner" verify "$RUNNER_TEMP/probe.apk"
