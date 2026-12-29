#!/usr/bin/env bash
set -euo pipefail
tools="$ANDROID_HOME/build-tools/35.0.0"
jar="$ANDROID_HOME/platforms/android-35/android.jar"
export CARGO_TARGET_X86_64_LINUX_ANDROID_LINKER="$NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/x86_64-linux-android24-clang"
export RUSTFLAGS="-C link-arg=-Wl,-z,max-page-size=16384"
cargo build --locked --release --lib --target x86_64-linux-android
work="$(mktemp -d "$RUNNER_TEMP/build.XXXXXXXX")"
mkdir -p "$work/classes" "$work/lib/x86_64"
cp "${CARGO_TARGET_DIR:-target}/x86_64-linux-android/release/libgitnotes_filesystem_tests.so" "$work/lib/x86_64/"
javac --release 8 -encoding UTF-8 -classpath "$jar" -d "$work/classes" android/Probe.java
jar cf "$work/probe.jar" -C "$work/classes" .
"$tools/d8" --lib "$jar" --min-api 24 --output "$work" "$work/probe.jar"
"$tools/aapt" package -f -A bridge/assets -M android/AndroidManifest.xml -I "$jar" -F "$work/unsigned.apk"
cd "$work"
zip -q unsigned.apk classes.dex lib/x86_64/*.so
"$tools/zipalign" -P 16 -f 4 unsigned.apk aligned.apk
keytool -genkeypair -keystore test.p12 -storetype PKCS12 -storepass android -keypass android -alias probe -keyalg RSA -keysize 2048 -validity 2 -dname CN=Probe
"$tools/apksigner" sign --ks test.p12 --ks-pass pass:android --out "$RUNNER_TEMP/probe.apk" aligned.apk
"$tools/apksigner" verify "$RUNNER_TEMP/probe.apk"
