"""Use a temporary test signer. No published keys, packages or network."""

from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from verify_download import verify_download, verify_manifest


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
        self.manifest.write_bytes(data)
        result = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", self.key, "-n", namespace],
                                input=data, check=True, capture_output=True, timeout=15)
        self.signature.write_bytes(result.stdout)

    def verify(self, identity="fixture"):
        return verify_manifest(self.manifest, self.pin, identity, "test-downloads")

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
