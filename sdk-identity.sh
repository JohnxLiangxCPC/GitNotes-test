#!/usr/bin/env bash
# Disposable test activity. Keys never leave this runner.
set -euo pipefail
tools="$ANDROID_HOME/build-tools/$BUILD_TOOLS_VERSION"
case "$1" in
  35) abi=arm64-v8a; target=aarch64 ;;
  36) abi=x86_64; target=x86_64 ;;
  *) exit 2 ;;
esac
ndk=27.3.13750724
cc="$ANDROID_HOME/ndk/$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin/$target-linux-android26-clang"
if [[ ! -x "$cc" ]]; then sdkmanager --install "ndk;$ndk" </dev/null; fi
scratch="$RUNNER_TEMP/fixture"
mkdir "$scratch"
mkdir "$scratch/assets"
cp android/storage.js "$scratch/assets/"
cp android/Check.java android/identity.c "$scratch/"
cp android_upgrade.py "$scratch/"
cd "$scratch"
for alias in first second; do
  keytool -genkeypair -keystore "$alias.p12" -storepass android -keypass android \
    -storetype PKCS12 -keyalg RSA -keysize 2048 -alias "$alias" -validity 1 -dname CN=Fixture
done
jar="$ANDROID_HOME/platforms/android-35/android.jar"
javac -encoding UTF-8 --release 8 -classpath "$jar" -d . Check.java
"$tools/d8" --lib "$jar" --min-api 26 dev/example/probe/Check*.class
mkdir -p "lib/$abi"
build() {
  local name="$1" code="$2" alias="$3" debug="$4" id="dev.example.probe${5:-}"
  cat > AndroidManifest.xml <<XML
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="$id" android:versionCode="$code">
  <uses-sdk android:minSdkVersion="26" android:targetSdkVersion="35"/>
  <permission android:name="$id.PRIVATE" android:protectionLevel="signature"/>
  <application android:allowBackup="false" android:label="$name" android:debuggable="$debug">
    <activity android:name="dev.example.probe.Check" android:exported="true"/>
    <provider android:name="dev.example.probe.Check\$Local" android:authorities="$id.files" android:exported="false"/>
  </application>
</manifest>
XML
  "$tools/aapt2" link -A assets --manifest AndroidManifest.xml -I "$ANDROID_HOME/platforms/android-35/android.jar" -o "unsigned-$name.apk"
  "$cc" -shared -fPIC -Wl,-z,max-page-size=16384 -DREVISION="$code" \
    identity.c -llog -o "lib/$abi/libidentity.so"
  zip -q -0 "unsigned-$name.apk" classes.dex "lib/$abi/libidentity.so"
  "$tools/zipalign" -P 16 -f 4 "unsigned-$name.apk" "aligned-$name.apk"
  "$tools/apksigner" sign --ks "$alias.p12" --ks-pass pass:android --out "$name.apk" "aligned-$name.apk"
}
current=1008
build baseline 1000 first false
build equal 1000 first false
build newer 1001 first false
build latest 1002 first false
build current "$current" first false
build older 999 first false
build unrelated 1001 second false
build debug 1001 first true
build parallel 1000 second false .parallel
build parallel-update 1001 second false .parallel
build parallel-latest 1002 second false .parallel
build parallel-current "$current" second false .parallel
build skip 1001 first false .skip
build skip-current "$current" first false .skip
for ((code=1003; code<current; code++)); do
  build "v$code" "$code" first false ".v$code"
  build "v$code-current" "$current" first false ".v$code"
done
build parallel-wrong 1001 first false .parallel
if [[ "$1" == 35 ]]; then
  abi=x86_64
  cc="$ANDROID_HOME/ndk/$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin/x86_64-linux-android26-clang"
  mkdir -p "lib/$abi"
  build control "$current" first false .control
fi
python3 - "$current" <<'PY'
from android_upgrade import identity, require_compatible
import subprocess
import sys
from pathlib import Path
current = int(sys.argv[1])
def read(name):
    return identity(Path(name + ".apk"), "dev.example.probe", personal=True)
base = read("baseline")
other = "dev.example.probe.parallel"
parallel = identity(Path("parallel.apk"), other, personal=True)
assert parallel[0] == base[0] and parallel[1] != base[1]
previous = identity(Path("parallel-update.apk"), other, personal=True)
latest = identity(Path("parallel-latest.apk"), other, personal=True)
require_compatible(parallel, previous)
require_compatible(parallel, latest)
require_compatible(read("newer"), read("latest"))
assert (base[0], read("newer")[0], read("latest")[0]) == (parallel[0], previous[0], latest[0]) == (1000, 1001, 1002)
middle = identity(Path("skip.apk"), "dev.example.probe.skip", personal=True)
assert middle == (1001, base[1])
pairs = [(read("latest"), "current", "dev.example.probe"),
         (parallel, "parallel-current", other),
         (middle, "skip-current", "dev.example.probe.skip")]
for code in range(1003, current):
    package = f"dev.example.probe.v{code}"
    source = identity(Path(f"v{code}.apk"), package, personal=True)
    assert source == (code, base[1])
    pairs.append((source, f"v{code}-current", package))
assert sorted(source[0] for source, _, _ in pairs) == list(range(1000, current))
for source, name, package in pairs:
    target = identity(Path(name + ".apk"), package, personal=True)
    require_compatible(source, target)
    assert target[0] == current
    print("PASS upgrade pair", package, source[0], target[0])
assert identity(Path("parallel-wrong.apk"), other, personal=True)[1] == base[1]
Path("target-version").write_text(str(current), encoding="ascii")
print("PASS", len(pairs), "package IDs, two test signers and matching upgrades")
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
