"""Verify an OpenSSH-signed checksum list before checking selected downloads."""

from hashlib import file_digest, sha256
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


def verify_manifest(manifest, policy_sha256, identity, namespace, *, manifest_sha256):
    payload = manifest.read_bytes()
    policy = manifest.with_suffix(".signers").read_bytes()
    if sha256(policy).hexdigest() != policy_sha256:
        raise ValueError("Unexpected signing policy")
    # Give OpenSSH the exact policy just checked, even if the original changes.
    with TemporaryDirectory() as temp:
        trusted = Path(temp) / "allowed_signers"
        trusted.write_bytes(policy)
        result = subprocess.run(
            ["ssh-keygen", "-Y", "verify", "-f", trusted, "-I", identity, "-n", namespace,
             "-s", manifest.with_suffix(".sha256.sig")],
            input=payload, capture_output=True, timeout=15,
        )
    if result.returncode:
        raise ValueError("Invalid signature or unsupported OpenSSH verifier")
    # A previous release can have a valid signature from the same signer.
    # Compare the exact bytes given to OpenSSH with this verifier's release.
    if sha256(payload).hexdigest() != manifest_sha256:
        raise ValueError("Signed manifest does not match this release")
    hashes = {}
    for line in payload.decode("ascii").splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  ([A-Za-z0-9][A-Za-z0-9._-]*)", line)
        if not match or match[2] in hashes:
            raise ValueError("Invalid or duplicate checksum entry")
        hashes[match[2]] = match[1]
    if not hashes:
        raise ValueError("Empty checksum list")
    return hashes


def verify_download(path, hashes):
    if path.name not in hashes or path.is_symlink() or not path.is_file():
        raise ValueError("Expected a listed regular file with its original name")
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != hashes[path.name]:
            raise ValueError("Download does not match signed checksum")
