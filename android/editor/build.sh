#!/usr/bin/env bash
# Build only the test Activity. The output folder contains the isolated editor bundle.
set -euo pipefail
cd "$(dirname "$0")"
assets="$(realpath "$1")"
tools="$ANDROID_HOME/build-tools/35.0.0"
jar="$ANDROID_HOME/platforms/android-35/android.jar"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
javac --release 11 -encoding UTF-8 -cp "$jar" -d "$tmp" EditorActivity.java
"$tools/d8" --min-api 26 --lib "$jar" --output "$tmp" "$tmp"/dev/gitnotes/test/editor/*.class
mkdir "$tmp/assets"
cp index.html probe.js "$assets/editor.js" "$assets/licenses.md" "$tmp/assets/"
"$tools/aapt2" link -I "$jar" --manifest AndroidManifest.xml -A "$tmp/assets" -o "$tmp/raw.apk"
(cd "$tmp" && zip -q raw.apk classes.dex)
"$tools/zipalign" 4 "$tmp/raw.apk" "$tmp/aligned.apk"
export FIXTURE_PASS
FIXTURE_PASS="$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
keytool -genkeypair -keystore "$tmp/test.p12" -storepass:env FIXTURE_PASS -alias fixture \
    -keyalg RSA -keysize 2048 -validity 1 -dname "CN=Disposable Android editor test"
"$tools/apksigner" sign --ks "$tmp/test.p12" --ks-pass env:FIXTURE_PASS \
    --out "$assets/fixture.apk" "$tmp/aligned.apk"
"$tools/apksigner" verify "$assets/fixture.apk"
sha256sum "$assets/editor.js" "$assets/fixture.apk"
