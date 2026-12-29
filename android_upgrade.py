"""Read APK identity with Android SDK tools before offering an in-place update."""

import argparse
import os
from pathlib import Path
import re
import subprocess
from zipfile import BadZipFile


def identity(apk, package, *, require_debug=False, personal=False):
    tools = Path(os.environ["ANDROID_HOME"]) / "build-tools" / os.getenv("BUILD_TOOLS_VERSION", "37.0.0")
    path = apk.absolute()
    manifest = subprocess.check_output([tools / "aapt2", "dump", "badging", path], text=True)
    match = re.match(r"package: name='([^']+)' versionCode='([0-9]+)'", manifest)
    if not match or match[1] != package:
        raise RuntimeError("Unexpected Android package for upgrade")
    debug = "application-debuggable" in manifest.splitlines()
    if require_debug and not debug:
        raise RuntimeError("Storage probes require debuggable APKs")
    if personal:
        if debug:
            raise RuntimeError("Personal upgrades must not be debuggable")
        # Git Notes uses a single 32-bit versionCode. Do not silently ignore
        # an additional high word when comparing versions on API 28+.
        tree = subprocess.check_output(
            [tools / "aapt2", "dump", "xmltree", "--file", "AndroidManifest.xml", path], text=True)
        if "versionCodeMajor" in tree:
            raise RuntimeError("Unsupported Android versionCodeMajor")
    certs = subprocess.check_output([tools / "apksigner", "verify", "--print-certs", path], text=True)
    signers = re.findall(r"^.*certificate SHA-256 digest: ([0-9a-fA-F]{64})$", certs, re.MULTILINE)
    if len(signers) != 1:
        raise RuntimeError("Expected one verified signing certificate")
    return int(match[2]), signers[0].lower()


def require_compatible(original, candidate):
    version, signer = original
    updated, replacement = candidate
    if signer != replacement or updated < version:
        raise RuntimeError("Upgrade requires the same signer and no version downgrade")
