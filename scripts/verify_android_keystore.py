"""Validate a PKCS#12 signing identity with the JDK, without exporting its key."""

from hashlib import sha256
import os
from pathlib import Path
import subprocess


def verify_keystore(store, password, alias, certificate_sha256, *, excluded=(), live=None):
    """For a backup check, pass the normal keystore path even if it is missing."""
    if live is not None and (store.resolve() == live.resolve()
                             or (live.exists() and store.exists() and store.samefile(live))):
        raise RuntimeError("Select an independent backup, not the active signing file")
    for path in (store, password):
        if not path.is_file():
            raise RuntimeError(f"Missing {path.name}. Restore the private backup")
        if (any(path.resolve().is_relative_to(folder.resolve()) for folder in excluded)
                or any((parent / ".git").is_file() or (parent / ".git/HEAD").is_file()
                       for parent in path.resolve().parents)):
            raise RuntimeError("Keep signing files outside the repository and build directory")
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise RuntimeError("Use private regular signing files with mode 600")
        if path.parent.stat().st_mode & 0o077:
            raise RuntimeError("Use a private signing directory with mode 700")

    if live is not None and (store.parent.samefile(password.parent) or store.samefile(password)):
        raise RuntimeError("Keep the independent backup separate from its password")

    def stamp():
        return [(s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
                for s in (store.stat(), password.stat())]

    initial = stamp()
    java = os.getenv("JAVA_HOME")
    tool = Path(java) / "bin/keytool" if java else "keytool"
    key = ["-alias", alias, "-storetype", "PKCS12", "-keystore", store, "-storepass:file", password]
    try:
        result = subprocess.run([tool, "-exportcert", *key], stdin=subprocess.DEVNULL,
                                capture_output=True, check=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Cannot read personal signing certificate. Check the backup and JDK") from None
    if sha256(result.stdout).hexdigest() != certificate_sha256:
        raise RuntimeError("Wrong personal signing certificate. Restore the original private backup")
    # A trusted certificate entry also passes -exportcert, even if the backup
    # cannot sign. Keep the PKCS#10 proof in memory and let the JDK verify it.
    try:
        proof = subprocess.run([tool, "-certreq", *key], stdin=subprocess.DEVNULL,
                               capture_output=True, check=True, timeout=30)
        subprocess.run([tool, "-printcertreq"], input=proof.stdout,
                       capture_output=True, check=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Cannot verify private signing key. Check the encrypted backup and password") from None
    if stamp() != initial:
        raise RuntimeError("Signing files changed during verification")
