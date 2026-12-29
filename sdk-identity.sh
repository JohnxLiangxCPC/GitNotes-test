#!/usr/bin/env bash
# Disposable test activity. Keys never leave this runner.
set -euo pipefail
tools="$ANDROID_HOME/build-tools/$BUILD_TOOLS_VERSION"
scratch="$RUNNER_TEMP/fixture"
mkdir "$scratch"
mkdir "$scratch/assets"
cp android/storage.js "$scratch/assets/"
cp android/Check.java "$scratch/"
cp android_upgrade.py "$scratch/"
cd "$scratch"
for alias in first second; do
  keytool -genkeypair -keystore "$alias.p12" -storepass android -keypass android \
    -storetype PKCS12 -keyalg RSA -keysize 2048 -alias "$alias" -validity 1 -dname CN=Fixture
done
jar="$ANDROID_HOME/platforms/android-35/android.jar"
javac -encoding UTF-8 --release 8 -classpath "$jar" -d . Check.java
"$tools/d8" --lib "$jar" --min-api 26 dev/example/probe/Check*.class
build() {
  local name="$1" code="$2" alias="$3" debug="$4"
  printf '<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="dev.example.probe" android:versionCode="%s"><uses-sdk android:minSdkVersion="26" android:targetSdkVersion="35"/><application android:allowBackup="false" android:label="%s" android:debuggable="%s"><activity android:name=".Check" android:exported="true"/></application></manifest>' \
    "$code" "$name" "$debug" > AndroidManifest.xml
  "$tools/aapt2" link -A assets --manifest AndroidManifest.xml -I "$ANDROID_HOME/platforms/android-35/android.jar" -o "unsigned-$name.apk"
  zip -q "unsigned-$name.apk" classes.dex
  "$tools/zipalign" -P 16 -f 4 "unsigned-$name.apk" "aligned-$name.apk"
  "$tools/apksigner" sign --ks "$alias.p12" --ks-pass pass:android --out "$name.apk" "aligned-$name.apk"
}
build baseline 1000 first false
build equal 1000 first false
build newer 1001 first false
build older 999 first false
build unrelated 1001 second false
build debug 1001 first true
python3 - <<'PY'
from android_upgrade import identity, require_compatible
import subprocess
from pathlib import Path
def read(name):
    return identity(Path(name + ".apk"), "dev.example.probe", personal=True)
base = read("baseline")
for name in ("equal","newer","older","unrelated","debug","unsigned-newer"):
    try:
        info = read(name)
        require_compatible(base, info)
    except (RuntimeError, subprocess.CalledProcessError) as err:
        print(name,"rejected",type(err).__name__)
        if name == "unsigned-newer":
            assert isinstance(err, subprocess.CalledProcessError)
        elif name == "debug":
            assert "debuggable" in str(err)
        else:
            assert name in ("older","unrelated") and "same signer" in str(err)
    else:
        assert name in ("equal","newer")
        print(name,"compatible",info[0])
PY
