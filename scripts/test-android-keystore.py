"""Exercise recovery using only a disposable key, certificate and password."""

from hashlib import sha256
import os
from pathlib import Path
import secrets
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from verify_android_keystore import verify_keystore


@unittest.skipUnless(os.name == "posix", "requires private POSIX directories")
class KeystoreTests(unittest.TestCase):
    alias = "fixture"

    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.active = root / "active" / "fixture.p12"
        cls.backup = root / "offline copy" / "fixture.p12"
        for path in (cls.active, cls.backup):
            path.parent.mkdir(mode=0o700)
        cls.password = cls.active.with_suffix(".pass")
        cls.password.write_text(secrets.token_hex(24) + "\n")
        cls.password.chmod(0o600)
        cls.keytool(cls.active, "-genkeypair", "-keyalg", "RSA", "-keysize", "2048",
                    "-dname", "CN=Fixture", "-validity", "2")
        cls.cert = cls.keytool(cls.active, "-exportcert")
        cls.pin = sha256(cls.cert).hexdigest()
        shutil.copyfile(cls.active, cls.backup)
        cls.backup.chmod(0o600)
        cls.active.unlink()

    @classmethod
    def keytool(cls, store, *args, data=b""):
        java = os.getenv("JAVA_HOME")
        tool = Path(java) / "bin/keytool" if java else "keytool"
        return subprocess.run(
            [tool, *args, "-alias", cls.alias, "-keystore", store,
             "-storetype", "PKCS12", "-storepass:file", cls.password],
            input=data, capture_output=True, check=True, timeout=30,
        ).stdout

    def test_recovery_without_original(self):
        before = self.backup.read_bytes()
        verify_keystore(self.backup, self.password, self.alias, self.pin, live=self.active)
        self.assertFalse(self.active.exists())
        self.assertEqual(before, self.backup.read_bytes())

    def test_certificate_only_is_insufficient(self):
        store = self.backup.with_name("public.p12")
        self.keytool(store, "-importcert", "-noprompt", data=self.cert)
        store.chmod(0o600)
        self.assertEqual(self.keytool(store, "-exportcert"), self.cert)
        with self.assertRaisesRegex(RuntimeError, "private signing key"):
            verify_keystore(store, self.password, self.alias, self.pin, live=self.active)

    def test_reject_wrong_password_and_wrong_identity(self):
        wrong = self.password.with_name("wrong.pass")
        wrong.write_text(secrets.token_hex(24) + "\n")
        wrong.chmod(0o600)
        with self.assertRaisesRegex(RuntimeError, "Cannot read"):
            verify_keystore(self.backup, wrong, self.alias, self.pin, live=self.active)
        with self.assertRaisesRegex(RuntimeError, "Wrong personal signing certificate"):
            verify_keystore(self.backup, self.password, self.alias, "0" * 64, live=self.active)

    def test_backup_separation(self):
        colocated = self.password.with_name("copy.p12")
        shutil.copyfile(self.backup, colocated)
        colocated.chmod(0o600)
        linked = self.backup.with_name("linked.p12")
        linked.hardlink_to(self.password)
        for path in (colocated, linked):
            with self.subTest(name=path.name), self.assertRaisesRegex(RuntimeError, "separate"):
                verify_keystore(path, self.password, self.alias, self.pin, live=self.active)
        with self.assertRaisesRegex(RuntimeError, "independent"):
            verify_keystore(self.backup, self.password, self.alias, self.pin, live=self.backup)


if __name__ == "__main__":
    unittest.main()
