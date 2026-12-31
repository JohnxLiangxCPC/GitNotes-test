"""Prove a separate encrypted OpenSSH backup can sign, without activating it."""

from hashlib import sha256
import os
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory


def verify_backup(backup, active, password, policy, pin, identity, namespace):
    if os.name != "posix" or not all(p.is_absolute() for p in (backup, active, password)):
        raise ValueError("Use absolute paths on a trusted POSIX signing host")
    if (backup.resolve() == active.resolve() or (active.exists() and backup.samefile(active))
            or backup.samefile(password) or backup.parent.samefile(password.parent)):
        raise ValueError("Use an independent backup kept separately from its password")

    def metadata():
        stamps = []
        for path in (backup, password):
            info = path.stat()
            if (path.is_symlink() or not path.is_file() or not info.st_size
                    or info.st_mode & 0o077 or path.parent.stat().st_mode & 0o077
                    or any((d / ".git/HEAD").is_file() or (d / ".git").is_file()
                           for d in path.resolve().parents)):
                raise ValueError("Keep private regular files in private directories outside Git")
            stamps.append((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
        return stamps

    initial = metadata()
    if sha256(policy).hexdigest() != pin:
        raise ValueError("Unexpected signing policy")
    # Never sign caller-supplied content. This cannot parse as a checksum list.
    challenge = b"Offline backup check\0" + secrets.token_bytes(32)
    with TemporaryDirectory() as folder:
        helper = Path(folder) / "askpass"
        trusted = Path(folder) / "allowed_signers"
        proof = Path(folder) / "proof.sig"
        trusted.write_bytes(policy)
        # Only the password path crosses the process boundary. Require exactly
        # one prompt so an unencrypted key cannot pass the recovery drill.
        helper.write_text('#!/bin/sh\nset -eC\n: > "$0.used"\nexec /bin/cat < "$BACKUP_PASSWORD_FILE"\n')
        helper.chmod(0o700)
        env = dict(os.environ, SSH_ASKPASS=str(helper), SSH_ASKPASS_REQUIRE="force",
                   BACKUP_PASSWORD_FILE=str(password))
        env.pop("SSH_AUTH_SOCK", None)
        result = subprocess.run(
            ["ssh-keygen", "-Y", "sign", "-f", backup, "-n", namespace],
            input=challenge, capture_output=True, env=env, timeout=30, start_new_session=True,
        )
        if result.returncode or not helper.with_suffix(".used").is_file():
            raise ValueError("Cannot sign with the encrypted backup and supplied password")
        proof.write_bytes(result.stdout)
        check = subprocess.run(
            ["ssh-keygen", "-Y", "verify", "-f", trusted, "-I", identity, "-n", namespace, "-s", proof],
            input=challenge, capture_output=True, timeout=15,
        )
        if check.returncode:
            raise ValueError("Backup does not match the trusted signer")
    if metadata() != initial:
        raise ValueError("Backup or password changed during verification")
