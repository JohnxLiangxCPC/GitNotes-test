"""Use a temporary test signer. No published keys, packages or network."""

from hashlib import file_digest, sha256
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from verify_download import verify_download, verify_downloads, verify_manifest
from verify_signer_backup import verify_backup


@unittest.skipUnless(os.name == "posix", "Signing recovery requires POSIX file permissions")
class BackupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="清單 recovery ")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.active = root / "active"
        self.password = root / "password"
        self.backup = root / "copy" / "backup"
        self.backup.parent.mkdir(mode=0o700)
        self.password.write_text("fixture-only\n")
        self.password.chmod(0o600)
        self.generate(self.active)
        shutil.copy(self.active, self.backup)
        key = self.active.with_suffix(".pub").read_bytes().split()
        self.policy = b'fixture namespaces="test-downloads" ' + b" ".join(key[:2]) + b"\n"
        self.pin = sha256(self.policy).hexdigest()

    def generate(self, path, password="fixture-only"):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", password, "-f", path],
                       check=True, stdin=subprocess.DEVNULL, timeout=15)

    def check(self):
        verify_backup(self.backup, self.active, self.password, self.policy,
                      self.pin, "fixture", "test-downloads")

    def test_recovery_without_active_key_and_wrong_password(self):
        original = self.backup.read_bytes()
        self.active.unlink()
        self.check()
        self.password.write_text("wrong fixture password\n")
        with self.assertRaisesRegex(ValueError, "Cannot sign"):
            self.check()
        self.assertEqual(self.backup.read_bytes(), original)
        self.assertFalse(self.active.exists())

    def test_reject_live_aliases_and_exposed_backup(self):
        self.backup.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "private"):
            self.check()
        self.backup.unlink()
        self.backup.hardlink_to(self.active)
        with self.assertRaisesRegex(ValueError, "independent"):
            self.check()
        self.backup.unlink()
        self.backup.symlink_to(self.active)
        with self.assertRaisesRegex(ValueError, "independent"):
            self.check()

    def test_reject_repository_and_password_beside_key(self):
        marker = self.backup.parent / ".git"
        marker.touch()
        with self.assertRaisesRegex(ValueError, "outside Git"):
            self.check()
        marker.unlink()
        self.password = self.password.rename(self.backup.parent / "password")
        with self.assertRaisesRegex(ValueError, "independent"):
            self.check()

    def test_reject_public_plain_and_wrong_keys(self):
        self.backup.write_bytes(self.active.with_suffix(".pub").read_bytes())
        with self.assertRaisesRegex(ValueError, "Cannot sign"):
            self.check()
        self.backup.unlink()
        self.generate(self.backup, "")
        with self.assertRaisesRegex(ValueError, "Cannot sign"):
            self.check()
        self.backup.unlink()
        self.generate(self.backup)
        with self.assertRaisesRegex(ValueError, "trusted signer"):
            self.check()
        self.policy += b"\n"
        with self.assertRaisesRegex(ValueError, "policy"):
            self.check()


class DownloadTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="清單 test ")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.key = root / "test"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.key],
                       check=True, stdin=subprocess.DEVNULL, timeout=15)
        public = self.key.with_suffix(".pub").read_bytes().split()
        self.policy = root / "builds.signers"
        allowed = b'fixture namespaces="test-downloads" ' + b" ".join(public[:2]) + b"\n"
        self.policy.write_bytes(allowed)
        self.pin = sha256(allowed).hexdigest()
        self.manifest = root / "builds.sha256"
        self.signature = root / "builds.sha256.sig"
        self.file = root / "Example-1.zip"
        data = b"fixture\r\n\x00\xff"
        self.file.write_bytes(data)
        self.row = sha256(data).hexdigest().encode() + b"  Example-1.zip\n"

    def sign(self, data, namespace="test-downloads"):
        self.release_digest = sha256(data).hexdigest()
        self.manifest.write_bytes(data)
        result = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", self.key, "-n", namespace],
                                input=data, check=True, capture_output=True, timeout=15)
        self.signature.write_bytes(result.stdout)

    def verify(self, identity="fixture"):
        return verify_manifest(self.manifest, self.pin, identity, "test-downloads",
                               manifest_sha256=self.release_digest)

    def test_previous_signed_manifest_does_not_match_current_release(self):
        self.sign(self.row)
        previous = self.signature.read_bytes()
        verify_download(self.file, self.verify())

        current = self.row.replace(b"Example-1.zip", b"Example-2.zip")
        self.sign(current)
        self.assertIn("Example-2.zip", self.verify())

        # Restore the complete older pair, keeping the current trusted digest.
        self.manifest.write_bytes(self.row)
        self.signature.write_bytes(previous)
        with self.assertRaisesRegex(ValueError, "does not match this release"):
            self.verify()

    def test_signed_bytes_and_filename(self):
        self.sign(self.row)
        hashes = self.verify()
        verify_download(self.file, hashes)
        renamed = self.file.with_name("copy.zip")
        renamed.write_bytes(self.file.read_bytes())
        with self.assertRaises(ValueError):
            verify_download(renamed, hashes)
        self.file.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            verify_download(self.file, hashes)

    @unittest.skipUnless(os.name == "nt", "Windows file metadata")
    def test_new_downloads_keep_identity_on_open(self):
        payload = self.file.read_bytes()
        for i in range(256):
            path = self.file.with_name(f"fresh-{i}.zip")
            path.write_bytes(payload)
            verify_download(path, {path.name: sha256(payload).hexdigest()})

    def test_handle_ctime_must_stay_stable(self):
        self.sign(self.row)
        hashes = self.verify()
        initial = self.file.lstat()
        fields = ("st_mode", "st_dev", "st_ino", "st_size", "st_mtime_ns")
        different = SimpleNamespace(**{k: getattr(initial, k) for k in fields},
                                    st_ctime_ns=initial.st_ctime_ns + 100)
        with patch("verify_download.os.fstat", return_value=different):
            if os.name == "nt":
                verify_download(self.file, hashes)
            else:
                with self.assertRaisesRegex(ValueError, "changed"):
                    verify_download(self.file, hashes)
        with patch("verify_download.os.fstat", side_effect=[initial, different]):
            with self.assertRaisesRegex(ValueError, "changed"):
                verify_download(self.file, hashes)

    def test_changed_after_last_read_is_not_verified(self):
        self.sign(self.row)
        hashes = self.verify()

        def finish(stream, algorithm):
            result = file_digest(stream, algorithm)
            with self.file.open("ab") as output:
                output.write(b"late write")
            return result

        with patch("verify_download.file_digest", finish), self.assertRaisesRegex(ValueError, "changed"):
            verify_download(self.file, hashes)

    def test_replacement_with_same_size_and_mtime_is_not_verified(self):
        self.sign(self.row)
        hashes = self.verify()
        before = self.file.stat()
        other = self.file.with_name("replacement")
        other.write_bytes(self.file.read_bytes())
        os.utime(other, ns=(before.st_atime_ns, before.st_mtime_ns))
        original = Path.open

        def replace(path, *args, **kwargs):
            if path == self.file:
                other.replace(path)
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", replace), self.assertRaisesRegex(ValueError, "changed"):
            verify_download(self.file, hashes)

    def test_check_all_files_again_after_last_digest(self):
        second = self.file.with_name("second.zip")
        second.write_bytes(self.file.read_bytes())
        self.sign(self.row + self.row.replace(b"Example-1.zip", b"second.zip"))
        hashes = self.verify()
        paths = [self.file, second]
        verify_downloads(paths, hashes)

        def finish(stream, algorithm):
            result = file_digest(stream, algorithm)
            if Path(stream.name) == second:
                with self.file.open("ab") as output:
                    output.write(b"late write")
            return result

        with patch("verify_download.file_digest", finish), self.assertRaisesRegex(ValueError, "changed"):
            verify_downloads(paths, hashes)

    @unittest.skipUnless(os.name == "posix", "requires POSIX links")
    def test_symlink_to_correct_bytes_is_not_a_regular_download(self):
        self.sign(self.row)
        source = self.file.rename(self.file.with_name("original.zip"))
        self.file.symlink_to(source)
        with self.assertRaisesRegex(ValueError, "regular"):
            verify_download(self.file, self.verify())

    def test_signature_covers_exact_bytes(self):
        self.sign(self.row)
        self.manifest.write_bytes(self.row.replace(b"\n", b"\r\n"))
        with self.assertRaisesRegex(ValueError, "signature"):
            self.verify()
        self.manifest.write_bytes(self.row)
        self.signature.write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "signature"):
            self.verify()

    def test_identity_namespace_and_pinned_policy(self):
        self.sign(self.row, "different")
        with self.assertRaisesRegex(ValueError, "signature"):
            self.verify()
        self.sign(self.row)
        with self.assertRaisesRegex(ValueError, "signature"):
            self.verify("unknown")
        self.policy.write_bytes(self.policy.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "policy"):
            self.verify()

    def test_unsafe_or_ambiguous_signed_list(self):
        for data in (b"", self.row * 2, self.row[1:], self.row.replace(b"Example", b"../Example")):
            with self.subTest(data=data):
                self.sign(data)
                with self.assertRaisesRegex(ValueError, "checksum"):
                    self.verify()


if __name__ == "__main__":
    unittest.main()
