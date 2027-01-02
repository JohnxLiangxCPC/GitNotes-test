"""Verify an OpenSSH-signed checksum list before checking selected downloads."""

from contextlib import ExitStack
from hashlib import file_digest, sha256
import os
from pathlib import Path
import re
import stat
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
    verify_downloads([path], hashes)


def verify_downloads(paths, hashes):
    """Keep each file open and recheck the full set before reporting success."""
    def stamp(info):
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Expected a regular download")
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    with ExitStack() as stack:
        files = []
        for path in paths:
            if path.name not in hashes:
                raise ValueError("Expected a listed regular file with its original name")
            initial = stamp(path.lstat())
            stream = stack.enter_context(path.open("rb"))
            opened = stamp(os.fstat(stream.fileno()))
            # Windows can report a different ctime via the path and handle.
            # Still require the same file ID, size and mtime, and retain both
            # complete stamps for independent comparisons after hashing.
            same = initial[:-1] == opened[:-1] if os.name == "nt" else initial == opened
            if not same or stamp(path.lstat()) != initial:
                raise ValueError("Download changed during verification")
            files.append((path, stream, initial, opened))
        for path, stream, _, _ in files:
            if file_digest(stream, "sha256").hexdigest() != hashes[path.name]:
                raise ValueError("Download does not match signed checksum")
        for path, stream, initial, opened in files:
            if stamp(os.fstat(stream.fileno())) != opened or stamp(path.lstat()) != initial:
                raise ValueError("Download changed during verification")
