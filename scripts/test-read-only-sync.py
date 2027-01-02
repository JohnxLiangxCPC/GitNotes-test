"""Exercise the read-only synchronization checks with two local Git repositories."""

import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from read_only_sync import ReadOnlySync


class ReadOnlySyncTests(unittest.TestCase):
    def git(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.check_output(
            ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=Tester",
             "-c", "user.email=test@example.org", *args],
            cwd=self.root, env=env, timeout=10,
        )

    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory()))
        self.root = home / "work"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.first = self.root / "first.md"
        self.second = self.root / "second.md"
        for path in (self.first, self.second):
            path.write_text(path.stem)
            self.git("add", path.name)
            self.git("commit", "-qm", path.stem)
        self.remote = home / "peer.git"
        self.git("clone", "--bare", "-q", ".", str(self.remote))
        self.git("remote", "add", "origin", str(self.remote))
        self.monitor = ReadOnlySync(self.git, [self.first, self.second])
        self.git("fetch", "-q", "origin")
        self.monitor.fetched()
        self.monitor.verify(self.remote, 1)

    def test_missing_or_extra_fetch_and_push_discovery(self):
        for expected in (0, 2):
            with self.assertRaisesRegex(RuntimeError, "request count"):
                self.monitor.verify(self.remote, expected)
        self.monitor.fetched()
        self.monitor.verify(self.remote, 2)
        self.monitor.pushes.append("GET")
        with self.assertRaisesRegex(RuntimeError, "request count"):
            self.monitor.verify(self.remote, 2)

    def test_identical_replacement_with_clean_git_status(self):
        path = self.second
        replacement = path.with_suffix(".tmp")
        replacement.write_bytes(path.read_bytes())
        replacement.replace(path)
        self.assertFalse(self.git("status", "--porcelain"))
        with self.assertRaisesRegex(RuntimeError, "changed a note"):
            self.monitor.verify(self.remote, 1)

    def test_moved_tracking_branch(self):
        self.git("update-ref", "refs/remotes/origin/main", "HEAD^")
        with self.assertRaisesRegex(RuntimeError, "Git state"):
            self.monitor.verify(self.remote, 1)

    def test_new_local_commit_with_the_same_notes(self):
        self.git("commit", "--allow-empty", "-qm", "Unrelated")
        with self.assertRaisesRegex(RuntimeError, "Git state"):
            self.monitor.verify(self.remote, 1)

    def test_timestamp_only_change(self):
        stamp = self.first.stat().st_mtime_ns
        os.utime(self.first, ns=(stamp, stamp + 2_000_000_000))
        with self.assertRaisesRegex(RuntimeError, "changed a note"):
            self.monitor.verify(self.remote, 1)

    def test_moved_remote_with_unchanged_checkout(self):
        self.git("-C", str(self.remote), "update-ref", "refs/heads/main", "HEAD^")
        with self.assertRaisesRegex(RuntimeError, "Git state"):
            self.monitor.verify(self.remote, 1)

    def test_staged_note_with_unchanged_head(self):
        self.first.write_text("staged")
        self.git("add", self.first.name)
        with self.assertRaisesRegex(RuntimeError, "Git state"):
            self.monitor.verify(self.remote, 1)


if __name__ == "__main__":
    unittest.main()
