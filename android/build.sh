#!/usr/bin/env bash
set -euo pipefail
tools="$ANDROID_HOME/build-tools/35.0.0"
jar="$ANDROID_HOME/platforms/android-35/android.jar"
work="$(mktemp -d "$RUNNER_TEMP/build.XXXXXXXX")"
mkdir -p "$work/classes"
cp -R bridge/assets "$work/assets"
# Add the same ViewPlugin to the pinned editor, before Android packaging.
python3 - "$work/assets/editor.js" <<'END'
from pathlib import Path
import sys, hashlib
p = Path(sys.argv[1])
assert hashlib.sha256(p.read_bytes()).hexdigest() == 'b32134c4c68d1a07f877a9edbca5daee0c42829eec9e1ce896b58e796951b347'
s = p.read_text()
helper = Path('bridge/editorCaret.ts').read_text()
lines = helper.splitlines()
assert lines[0] == 'import type { EditorView } from "@codemirror/view";'
js = '\n'.join(lines[1:]).replace('view: EditorView', 'view')
marker = '\t\t\tDy,\n\t\t\tI.updateListener'
assert s.count(marker) == 1
p.write_text(s.replace(marker, '\t\t\tWr.define(observeCaret),\n' + marker) + '\n' + js + '\n')
END
sha256sum bridge/editorCaret.ts "$work/assets/editor.js"
javac --release 8 -encoding UTF-8 -classpath "$jar" -d "$work/classes" android/Probe.java
jar cf "$work/probe.jar" -C "$work/classes" .
"$tools/d8" --lib "$jar" --min-api 30 --output "$work" "$work/probe.jar"
"$tools/aapt" package -f -A "$work/assets" -M android/AndroidManifest.xml -I "$jar" -F "$work/unsigned.apk"
cd "$work"
zip -q unsigned.apk classes.dex
"$tools/zipalign" -P 16 -f 4 unsigned.apk aligned.apk
keytool -genkeypair -keystore test.p12 -storetype PKCS12 -storepass android -keypass android -alias probe -keyalg RSA -keysize 2048 -validity 2 -dname CN=Probe
"$tools/apksigner" sign --ks test.p12 --ks-pass pass:android --out "$RUNNER_TEMP/probe.apk" aligned.apk
"$tools/apksigner" verify "$RUNNER_TEMP/probe.apk"
