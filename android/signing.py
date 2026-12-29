"""Compare two disposable Android Gradle debug signers with installed SDK tools."""
from hashlib import sha256
from pathlib import Path
import os
import re
import subprocess
import tempfile

if not __debug__:
    raise RuntimeError("assertions required")


def run(*args, env=None):
    return subprocess.run(args, env=env, check=True, stdout=subprocess.PIPE, timeout=60).stdout


def certificate(store):
    binary = Path(os.environ["JAVA_HOME"]) / "bin/keytool"
    der = run(binary, "-exportcert", "-keystore", store, "-alias", "androiddebugkey",
              "-storepass", "android")
    assert der
    return sha256(der).hexdigest()


def verify(apk):
    sdk = Path(os.environ["ANDROID_HOME"]) / "build-tools/35.0.0"
    report = run(sdk / "apksigner", "verify", "--print-certs", apk).decode()
    digests = re.findall(r"^Signer #1 certificate SHA-256 digest: ([0-9a-f]{64})$", report, re.M)
    assert len(digests) == 1
    return digests[0]


def build(home):
    env = dict(os.environ, ANDROID_USER_HOME=str(home))
    env.pop("ANDROID_SDK_HOME", None)
    subprocess.run(["gradle", "--no-daemon", "--console=plain", "clean", "assembleRelease"],
                   check=True, env=env, timeout=420)
    assert (home / "debug.keystore").is_file()
    (apk,) = Path("build/outputs/apk/release").glob("*.apk")
    return verify(apk)


def test():
    Path("settings.gradle").write_text("""
pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }
dependencyResolutionManagement { repositories { google(); mavenCentral() } }
rootProject.name = 'SignerProbe'
""")
    Path("build.gradle").write_text("""
plugins { id 'com.android.application' version '9.5.2' }
android {
    namespace = 'org.example.signingtest'
    compileSdk = 35
    defaultConfig { minSdk = 24; targetSdk = 35; versionCode = 1 }
    buildTypes {
        release {
            debuggable = false
            signingConfig = signingConfigs.debug
        }
    }
}
""")
    Path("src/main").mkdir(parents=True)
    Path("src/main/AndroidManifest.xml").write_text(
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android">'
        '<application android:allowBackup="false" /></manifest>')
    a, b = (Path.cwd() / name for name in ("first home", "other home"))
    for home in [a, b]:
        home.mkdir()
        assert not (home / "debug.keystore").exists()
    old = build(a)
    assert old == certificate(a / "debug.keystore")
    print("PASS generated key matches verified APK")
    assert not (b / "debug.keystore").exists()
    print("PASS alternate home has no key before build")
    other = build(b)
    assert old != other and other == certificate(b / "debug.keystore")
    print("PASS alternate home would yield incompatible update")
    assert certificate(a / "debug.keystore") == old == build(a)
    print("PASS original home restored upgrade signer")


with tempfile.TemporaryDirectory() as folder:
    os.chdir(folder)
    try:
        test()
    finally:
        os.chdir("..")
