"""Invariant checks for the read-only Git synchronization benchmark."""


class ReadOnlySync:
    """Verify an unchanged two-note checkout and count authenticated Git advertisements."""

    def __init__(self, git, paths):
        self.git = git
        self.tip = git("rev-parse", "HEAD")
        self.notes = {path: self.snapshot(path) for path in paths}
        self.pushes = []
        self.fetches = 0

    @staticmethod
    def snapshot(path):
        info = path.stat()
        return (info.st_ino, info.st_mtime_ns, path.read_bytes())

    def fetched(self):
        # Invoked by the loopback HTTP server only after authentication.
        self.fetches += 1

    def verify(self, remote, expected):
        git = self.git
        if self.pushes or self.fetches != expected:
            raise RuntimeError("Unexpected read-only Git request count")
        if (git("rev-parse", "HEAD") != self.tip
                or git("rev-parse", "refs/remotes/origin/main") != self.tip
                or git("-C", str(remote), "rev-parse", "HEAD") != self.tip
                or git("status", "--porcelain")):
            raise RuntimeError("Read-only comparison changed Git state")
        for path, original in self.notes.items():
            if (self.snapshot(path) != original
                    or git("-C", str(remote), "show", f"HEAD:{path.name}") != original[2]):
                raise RuntimeError("Read-only comparison changed a note")
