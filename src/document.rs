use crate::{pending_file::PendingFile, stable_file::Stamp};
use same_file::Handle;
use std::{
    fs,
    io::{self, Read, Seek, Write},
    path::{Path, PathBuf},
    sync::Arc,
};

#[derive(Debug, PartialEq, Eq)]
pub enum DiskStatus {
    Unchanged,
    Modified,
    ReadOnly,
}

/// Only these document checks carry path-free, user-facing permission advice.
#[derive(Debug)]
pub enum WriteRestriction {
    ReadOnly,
    Changed,
}

impl std::fmt::Display for WriteRestriction {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Self::ReadOnly => "唯讀檔案，請另存副本",
            Self::Changed => "原檔權限已變更，請確認後重試或另存副本",
        })
    }
}

impl std::error::Error for WriteRestriction {}

/// An open local document. Only the native picker supplies a path.
pub struct Document {
    pub(crate) path: PathBuf,
    pub(crate) parent_identity: String,
    pub(crate) workspace: Option<(PathBuf, String)>,
    original: Arc<SavedFile>,
    // Every accepted save advances version to reject stale write requests.
    // Only publishing new bytes can authorize an automatic Git commit.
    version: u32,
    written_revision: Option<u32>,
}

// Keep the original handle and bytes together. An in-flight check can
// retain both across a save without copying the text or granting write access.
struct SavedFile {
    identity: Handle,
    text: String,
}

/// A read-only view for checking disk contents outside the document lock.
/// Call is_current under the lock before using a result, including an error.
pub struct DiskCheck {
    path: PathBuf,
    parent_identity: String,
    original: Arc<SavedFile>,
    version: u32,
}

impl DiskCheck {
    pub fn is_current(&self, doc: &Document) -> bool {
        Arc::ptr_eq(&self.original, &doc.original)
            && self.version == doc.version
            && self.path.as_os_str() == doc.path.as_os_str()
            && self.parent_identity == doc.parent_identity
    }

    pub fn disk_status(&self) -> io::Result<DiskStatus> {
        self.original.disk_status(&self.path, &self.parent_identity)
    }
}

fn inspect(path: &Path) -> io::Result<fs::Metadata> {
    let metadata = fs::symlink_metadata(path)?;
    if !metadata.is_file() {
        return Err(io::Error::other("請選擇一般檔案，無法儲存至符號連結"));
    }
    Ok(metadata)
}

// Compare bytes directly so a multi-byte character may cross a read boundary.
// Read at most one byte beyond the saved version even if the file keeps growing.
pub(crate) fn matches_saved(mut reader: impl Read, mut expected: &[u8]) -> io::Result<bool> {
    let mut buffer = [0u8; 16 * 1024];
    loop {
        let limit = buffer.len().min(expected.len().saturating_add(1));
        match reader.read(&mut buffer[..limit]) {
            Ok(0) => return Ok(expected.is_empty()),
            Ok(n) => {
                let Some(rest) = expected.strip_prefix(&buffer[..n]) else {
                    return Ok(false);
                };
                expected = rest;
            }
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(e),
        }
    }
}

fn ensure_parent(path: &Path, parent_identity: &str) -> io::Result<()> {
    let parent = path
        .parent()
        .ok_or_else(|| io::Error::other("無效的筆記路徑"))?;
    if crate::directory::identity(parent)? != parent_identity {
        return Err(io::Error::other("筆記資料夾已變更，請另存副本或重新開啟"));
    }
    Ok(())
}

impl SavedFile {
    fn matches_disk_with(
        &self,
        path: &Path,
        parent_identity: &str,
        compare: impl FnOnce(&fs::File, &[u8]) -> io::Result<bool>,
    ) -> io::Result<bool> {
        ensure_parent(path, parent_identity)?;
        let stamp =
            Stamp::file(inspect(path)?).ok_or_else(|| io::Error::other("無法確認筆記版本"))?;
        // A writer can change an already compared prefix while we read the
        // remainder. Validate the file version even after a byte-for-byte match.
        let (_, matched) = stamp.open_checked(path, |current| {
            if current != &self.identity {
                return Ok(false);
            }
            compare(current.as_file(), self.text.as_bytes())
        })?;
        ensure_parent(path, parent_identity)?;
        Ok(matched)
    }

    fn disk_status(&self, path: &Path, parent_identity: &str) -> io::Result<DiskStatus> {
        if !self.matches_disk_with(path, parent_identity, |file, saved| {
            matches_saved(file, saved)
        })? {
            return Ok(DiskStatus::Modified);
        }
        // A permission bit can warn before a save. Actual access is still
        // checked at write time, including ACLs and directory permissions.
        if self.identity.as_file().metadata()?.permissions().readonly() {
            return Ok(DiskStatus::ReadOnly);
        }
        Ok(DiskStatus::Unchanged)
    }
}

impl Document {
    pub fn open(path: &Path) -> io::Result<Self> {
        Self::open_with(path, |file| io::read_to_string(file))
    }

    fn open_with(
        path: &Path,
        read: impl FnOnce(&fs::File) -> io::Result<String>,
    ) -> io::Result<Self> {
        let stamp =
            Stamp::file(inspect(path)?).ok_or_else(|| io::Error::other("無法確認筆記版本"))?;
        let path = path.canonicalize()?;
        let parent = path
            .parent()
            .ok_or_else(|| io::Error::other("無效的筆記路徑"))?;
        let parent_identity = crate::directory::identity(parent)?;
        let (identity, saved) = stamp
            .open_checked(&path, |handle| read(handle.as_file()))
            .map_err(|error| {
                if error.kind() == io::ErrorKind::InvalidData {
                    io::Error::new(
                        error.kind(),
                        "檔案不是有效的 UTF-8，請確認編碼並將副本轉為 UTF-8 後再開啟",
                    )
                } else {
                    error
                }
            })?;
        if crate::directory::identity(parent)? != parent_identity {
            return Err(io::Error::other("筆記資料夾已變更"));
        }
        Ok(Self {
            path,
            parent_identity,
            original: Arc::new(SavedFile {
                identity,
                text: saved,
            }),
            workspace: None,
            version: 0,
            written_revision: None,
        })
    }

    pub fn name(&self) -> String {
        self.path
            .file_name()
            .unwrap_or_default()
            .to_string_lossy()
            .into_owned()
    }

    pub(crate) fn wrote_at(&self, revision: u32) -> bool {
        self.written_revision == Some(revision)
    }

    pub fn text(&self) -> &str {
        &self.original.text
    }

    pub fn disk_check(&self) -> DiskCheck {
        DiskCheck {
            path: self.path.clone(),
            parent_identity: self.parent_identity.clone(),
            original: Arc::clone(&self.original),
            version: self.version,
        }
    }

    pub(crate) fn shares_file_with(&self, other: &Self) -> bool {
        self.original.identity == other.original.identity
    }

    pub(crate) fn same_file_as(&self, path: &Path) -> io::Result<bool> {
        Ok(Handle::from_path(path)? == self.original.identity)
    }

    pub(crate) fn ensure_file(&self) -> io::Result<()> {
        ensure_parent(&self.path, &self.parent_identity)?;
        inspect(&self.path)?;
        if self.path.canonicalize()? != self.path || !self.same_file_as(&self.path)? {
            return Err(io::Error::other("筆記已被替換，請另存副本或重新開啟"));
        }
        Ok(())
    }

    pub fn matches_disk(&self) -> io::Result<bool> {
        self.original
            .matches_disk_with(&self.path, &self.parent_identity, |file, saved| {
                matches_saved(file, saved)
            })
    }

    pub fn disk_status(&self) -> io::Result<DiskStatus> {
        self.original.disk_status(&self.path, &self.parent_identity)
    }

    fn writable_permissions(&self) -> io::Result<fs::Permissions> {
        self.ensure_file()?;
        let permissions = self.original.identity.as_file().metadata()?.permissions();
        if permissions.readonly() {
            return Err(io::Error::new(
                io::ErrorKind::PermissionDenied,
                WriteRestriction::ReadOnly,
            ));
        }
        // Directory access alone can allow replacement of an unwritable file.
        let access = fs::OpenOptions::new().write(true).open(&self.path)?;
        if Handle::from_file(access)? != self.original.identity {
            return Err(io::Error::other("儲存時原檔已被替換"));
        }
        Ok(permissions)
    }

    pub(crate) fn lock_workspace_write(
        &self,
    ) -> io::Result<Option<crate::workspace::git::SyncGuard>> {
        match &self.workspace {
            Some((root, identity)) => crate::workspace::git::lock_workspace_write(root, identity),
            None => Ok(None),
        }
    }

    pub fn save(&mut self, expected: u32, revision: u32, text: String) -> io::Result<()> {
        // History restore calls save_checked under its own commit guard.
        let _sync = if text != self.original.text {
            self.lock_workspace_write()?
        } else {
            None
        };
        self.save_checked(expected, revision, text, || Ok(()))
    }

    pub(crate) fn save_checked(
        &mut self,
        expected: u32,
        revision: u32,
        text: String,
        check: impl FnOnce() -> io::Result<()>,
    ) -> io::Result<()> {
        self.save_with(expected, revision, text, check, |file, bytes| {
            file.write_all(bytes)
        })
    }

    fn save_with(
        &mut self,
        expected: u32,
        revision: u32,
        text: String,
        check: impl FnOnce() -> io::Result<()>,
        write: impl FnOnce(&mut fs::File, &[u8]) -> io::Result<()>,
    ) -> io::Result<()> {
        if expected != self.version || revision <= expected {
            return Err(io::Error::other("儲存要求已過期，請重新確認版本"));
        }
        let permissions = self.writable_permissions()?;
        // Undo and cancelled IME replacements can advance the editor revision
        // without changing any bytes. Keep the file identity and mtime intact.
        if text == self.original.text {
            check()?;
            self.verify_save_target(&permissions)?;
            self.version = revision;
            return Ok(());
        }
        let parent = self
            .path
            .parent()
            .ok_or_else(|| io::Error::other("無效的檔案路徑"))?;
        let mut temp = PendingFile::new_in_checked(parent, &self.parent_identity)?;
        write(temp.as_file_mut(), text.as_bytes())?;
        temp.as_file().sync_all()?;
        self.publish_save(temp, permissions, revision, text, check)
    }

    fn verify_save_target(&self, permissions: &fs::Permissions) -> io::Result<()> {
        if !self.matches_disk()? {
            return Err(io::Error::other("原檔已被其他程式修改，請另存副本"));
        }
        self.verify_save_permissions(permissions)
    }

    fn verify_save_permissions(&self, permissions: &fs::Permissions) -> io::Result<()> {
        // Writing and syncing a large file can outlast an access grant.
        // Do not publish a stale permission mask even when the text is identical.
        if &self.writable_permissions()? != permissions {
            return Err(io::Error::new(
                io::ErrorKind::PermissionDenied,
                WriteRestriction::Changed,
            ));
        }
        Ok(())
    }

    // Two independent editors can both finish comparing the same old file.
    // Serialize publication on that file, then recheck which file the name
    // still refers to. Use a separate open so closing this handle releases
    // the lock even if a background disk check retains the original.
    fn lock_publication(&self) -> io::Result<Handle> {
        let file = fs::OpenOptions::new()
            .read(true)
            .write(true)
            .open(&self.path)?;
        let guard = Handle::from_file(file)?;
        if guard != self.original.identity {
            return Err(io::Error::other("儲存時原檔已被替換"));
        }
        guard.as_file().try_lock().map_err(|error| match error {
            fs::TryLockError::WouldBlock => io::Error::new(
                io::ErrorKind::WouldBlock,
                "其他程式正在儲存這篇筆記，請稍後重試或另存副本",
            ),
            fs::TryLockError::Error(error) => error,
        })?;
        self.ensure_file()?;
        Ok(guard)
    }

    fn publish_save(
        &mut self,
        temp: PendingFile,
        permissions: fs::Permissions,
        revision: u32,
        text: String,
        check: impl FnOnce() -> io::Result<()>,
    ) -> io::Result<()> {
        let staged = temp.verify_contents(text.as_bytes(), || {
            check()?;
            self.verify_save_target(&permissions)
        })?;
        self.finish_save(temp, staged, permissions, revision, text)
    }

    fn finish_save(
        &mut self,
        temp: PendingFile,
        staged: Stamp,
        permissions: fs::Permissions,
        revision: u32,
        text: String,
    ) -> io::Result<()> {
        // The second staging read may take time. Compare the original again
        // through the lock owner (a separate read can fail on Windows).
        let guard = self.lock_publication()?;
        let file = guard.as_file();
        let original =
            Stamp::file(file.metadata()?).ok_or_else(|| io::Error::other("無法確認筆記版本"))?;
        if !matches_saved(file, self.original.text.as_bytes())? {
            return Err(io::Error::other("原檔已被其他程式修改，請另存副本"));
        }
        // An equal-length rewrite while reading the locked original can
        // preserve the stage's timestamps. Compare bytes through its handle.
        let mut stage = temp.as_file();
        stage.rewind()?;
        if Stamp::file(stage.metadata()?).as_ref() != Some(&staged)
            || !matches_saved(stage, text.as_bytes())?
            || Stamp::file(stage.metadata()?) != Some(staged)
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "暫存內容已變更，已停止儲存，請重試或另存副本",
            ));
        }
        if Stamp::file(file.metadata()?) != Some(original) {
            return Err(io::Error::other("原檔已被其他程式修改，請另存副本"));
        }
        self.verify_save_permissions(&permissions)?;
        stage.set_permissions(permissions)?;
        // Capture identity before publication so no fallible reopen follows a save.
        let replacement = Handle::from_file(temp.as_file().try_clone()?)?;
        temp.publish(&self.path, true)?;
        self.original = Arc::new(SavedFile {
            identity: replacement,
            text,
        });
        self.version = revision;
        self.written_revision = Some(revision);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::read_note;

    #[test]
    fn simultaneous_saves_cannot_both_publish() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("競寫.md");
        for _ in 0..8 {
            fs::write(&path, "original").unwrap();
            let first = Document::open(&path).unwrap();
            let second = Document::open(&path).unwrap();
            let ready = std::sync::Barrier::new(2);
            let write = |mut doc: Document, text: &str| {
                let result = doc.save_checked(0, 1, text.to_owned(), || {
                    ready.wait();
                    Ok(())
                });
                assert_eq!(doc.wrote_at(1), result.is_ok());
                result.is_ok()
            };
            let (a, b) = std::thread::scope(|scope| {
                let child = scope.spawn(|| write(first, "甲"));
                let b = write(second, "乙");
                (child.join().unwrap(), b)
            });
            assert_ne!(a, b, "exactly one writer must succeed");
            assert_eq!(
                fs::read_to_string(&path).unwrap(),
                if a { "甲" } else { "乙" }
            );
            assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 1);
        }
    }

    #[test]
    fn busy_publication_preserves_revision_and_allows_retry() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("note.md");
        fs::write(&path, "original").unwrap();
        let first = Document::open(&path).unwrap();
        let _reading = first.disk_check();
        let mut second = Document::open(&path).unwrap();
        let guard = first.lock_publication().unwrap();
        assert!(second.save(0, 1, "retry".into()).is_err());
        assert!(!second.wrote_at(1));
        assert_eq!(second.text(), "original");
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 1);
        drop(guard);
        assert_eq!(fs::read(&path).unwrap(), b"original");
        second.save(0, 1, "retry".into()).unwrap();
        assert!(second.wrote_at(1));
        assert_eq!(fs::read(&path).unwrap(), b"retry");
        assert!(first.lock_publication().is_err());
    }

    #[test]
    fn partial_write_on_full_disk_leaves_original_and_revision_retryable() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("note.md");
        let original = "\u{feff}原文\r\n";
        let draft = "\u{feff}新內容\r\n";
        fs::write(&path, original).unwrap();
        let mut doc = Document::open(&path).unwrap();
        let error = doc
            .save_with(
                0,
                1,
                draft.into(),
                || Ok(()),
                |file, bytes| {
                    file.write_all(&bytes[..4])?;
                    Err(io::ErrorKind::StorageFull.into())
                },
            )
            .unwrap_err();
        assert_eq!(error.kind(), io::ErrorKind::StorageFull);
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 1);
        assert_eq!(fs::read(&path).unwrap(), original.as_bytes());
        assert_eq!(doc.text(), original);
        assert!(doc.matches_disk().unwrap());
        doc.save(0, 1, draft.into()).unwrap();
        assert_eq!(fs::read(&path).unwrap(), draft.as_bytes());
    }

    #[test]
    fn altered_staged_bytes_keep_original_and_revision_retryable() {
        let original = "\u{feff}原文\r\n";
        let draft = "\u{feff}甲乙\r\n";
        for changed in ["\u{feff}甲丙\r\n", "\u{feff}甲", "\u{feff}甲乙\r\n尾"] {
            let dir = tempfile::tempdir().unwrap();
            let path = dir.path().join("note.md");
            fs::write(&path, original).unwrap();
            let mut doc = Document::open(&path).unwrap();
            let permissions = doc.writable_permissions().unwrap();
            let mut staged = PendingFile::new_in(dir.path()).unwrap();
            staged.as_file_mut().write_all(draft.as_bytes()).unwrap();
            staged.as_file().sync_all().unwrap();
            // A second writer changes the same file without replacing it.
            fs::write(staged.path(), changed).unwrap();
            let error = doc
                .publish_save(staged, permissions, 1, draft.into(), || Ok(()))
                .unwrap_err();
            assert_eq!(error.kind(), io::ErrorKind::InvalidData);
            assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 1);
            assert_eq!(fs::read(&path).unwrap(), original.as_bytes());
            assert_eq!(doc.text(), original);
            assert!(doc.matches_disk().unwrap());
            doc.save(0, 1, draft.into()).unwrap();
            assert_eq!(fs::read(&path).unwrap(), draft.as_bytes());
        }
    }

    #[test]
    fn same_size_stage_edit_during_target_check_preserves_revision() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("note.md");
        fs::write(&path, "original").unwrap();
        let mut doc = Document::open(&path).unwrap();
        let permissions = doc.writable_permissions().unwrap();
        let mut staged = PendingFile::new_in(dir.path()).unwrap();
        staged.as_file_mut().write_all(b"draft").unwrap();
        staged.as_file().sync_all().unwrap();
        let modified = staged.as_file().metadata().unwrap().modified().unwrap();
        let stage_path = staged.path().to_owned();
        let mut changed = false;
        let result = doc.publish_save(staged, permissions, 1, "draft".into(), || {
            // Replace bytes on the same file after the first comparison.
            // A second writer can preserve both length and modification time.
            let mut writer = fs::OpenOptions::new().write(true).open(&stage_path)?;
            writer.write_all(b"other")?;
            writer.set_modified(modified)?;
            drop(writer);
            assert_eq!(fs::metadata(&stage_path)?.modified()?, modified);
            assert_eq!(fs::read(&stage_path)?, b"other");
            changed = true;
            Ok(())
        });
        assert!(changed);
        assert_eq!(result.unwrap_err().kind(), io::ErrorKind::InvalidData);
        assert!(!stage_path.exists());
        assert_eq!(fs::read(&path).unwrap(), b"original");
        assert_eq!(doc.text(), "original");
        assert!(!doc.wrote_at(1));
        doc.save(0, 1, "draft".into()).unwrap();
        assert_eq!(fs::read(&path).unwrap(), b"draft");
        assert!(doc.wrote_at(1));
    }

    #[cfg(windows)]
    #[test]
    fn sharing_violation_after_staging_preserves_the_note_and_allows_retry() {
        use std::os::windows::fs::{MetadataExt, OpenOptionsExt};
        use windows_sys::Win32::Storage::FileSystem::{FILE_ATTRIBUTE_TEMPORARY, FILE_SHARE_READ};

        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("鎖定.md");
        fs::write(&path, "original").unwrap();
        let mut doc = Document::open(&path).unwrap();
        let mut reader = None;
        let result = doc.save_checked(0, 1, "draft".into(), || {
            reader = Some(
                fs::OpenOptions::new()
                    .read(true)
                    .share_mode(FILE_SHARE_READ)
                    .open(&path)?,
            );
            Ok(())
        });
        assert_eq!(result.unwrap_err().raw_os_error(), Some(32));
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 1);
        assert_eq!(fs::read(&path).unwrap(), b"original");
        assert_eq!(doc.text(), "original");
        assert!(!doc.wrote_at(1));
        drop(reader.take().unwrap());
        doc.save(0, 1, "draft".into()).unwrap();
        assert_eq!(fs::read(&path).unwrap(), b"draft");
        assert!(doc.wrote_at(1));
        let attributes = fs::metadata(&path).unwrap().file_attributes();
        assert_eq!(attributes & FILE_ATTRIBUTE_TEMPORARY, 0);
    }

    #[test]
    fn swapped_stage_keeps_both_files_and_revision_retryable() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("original.md");
        fs::write(&path, "before").unwrap();
        let mut doc = Document::open(&path).unwrap();
        let permissions = doc.writable_permissions().unwrap();
        let mut file = PendingFile::new_in(dir.path()).unwrap();
        file.as_file_mut().write_all(b"draft").unwrap();
        let staged = file.path().to_owned();
        fs::rename(&staged, dir.path().join("moved")).unwrap();
        fs::write(&staged, "replacement").unwrap();
        assert!(
            doc.publish_save(file, permissions, 1, "draft".into(), || Ok(()))
                .is_err()
        );
        assert_eq!(fs::read_to_string(&staged).unwrap(), "replacement");
        assert_eq!(fs::read_to_string(&path).unwrap(), "before");
        assert_eq!(doc.text(), "before");
        doc.save(0, 1, "draft".into()).unwrap();
        assert_eq!(fs::read_to_string(&path).unwrap(), "draft");
    }

    #[test]
    fn revoked_write_access_discards_staging_and_allows_same_revision_retry() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("access.md");
        fs::write(&path, "before").unwrap();
        let mut doc = Document::open(&path).unwrap();
        let initial = doc.writable_permissions().unwrap();
        let mut temp = PendingFile::new_in(dir.path()).unwrap();
        temp.as_file_mut().write_all(b"after").unwrap();
        let staged = temp.path().to_owned();
        let mut restricted = initial.clone();
        restricted.set_readonly(true);
        fs::set_permissions(&path, restricted).unwrap();
        let err = doc
            .publish_save(temp, initial.clone(), 1, "after".into(), || Ok(()))
            .unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::PermissionDenied);
        assert!(!staged.exists());
        assert_eq!(doc.text(), "before");
        assert_eq!(fs::read_to_string(&path).unwrap(), "before");
        assert_eq!(doc.disk_status().unwrap(), DiskStatus::ReadOnly);
        fs::set_permissions(&path, initial).unwrap();
        doc.save(0, 1, "after".into()).unwrap();
        assert_eq!(fs::read_to_string(path).unwrap(), "after");
    }

    #[cfg(unix)]
    #[test]
    fn tightened_mode_is_not_reverted_during_save() {
        use std::os::unix::fs::PermissionsExt;
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("private.md");
        fs::write(&path, "before").unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o644)).unwrap();
        let mut doc = Document::open(&path).unwrap();
        let initial = doc.writable_permissions().unwrap();
        let mut temp = PendingFile::new_in(dir.path()).unwrap();
        temp.as_file_mut().write_all(b"draft").unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        assert!(
            doc.publish_save(temp, initial, 1, "draft".into(), || Ok(()))
                .is_err()
        );
        assert_eq!(fs::read_to_string(&path).unwrap(), "before");
        doc.save(0, 1, "draft".into()).unwrap();
        assert_eq!(
            fs::metadata(path).unwrap().permissions().mode() & 0o777,
            0o600
        );
    }

    #[test]
    fn read_only_change_keeps_edits_retryable_and_prioritizes_mismatches() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("readonly.md");
        fs::write(&path, "before").unwrap();
        let mut doc = Document::open(&path).unwrap();
        let writable = fs::metadata(&path).unwrap().permissions();
        let mut readonly = writable.clone();
        readonly.set_readonly(true);
        fs::set_permissions(&path, readonly.clone()).unwrap();
        assert_eq!(doc.disk_status().unwrap(), DiskStatus::ReadOnly);
        let err = doc.save(0, 1, "after".into()).unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::PermissionDenied);
        assert_eq!(fs::read_to_string(&path).unwrap(), "before");
        fs::set_permissions(&path, writable.clone()).unwrap();
        assert_eq!(doc.disk_status().unwrap(), DiskStatus::Unchanged);
        doc.save(0, 1, "after".into()).unwrap();
        fs::write(&path, "other").unwrap();
        fs::set_permissions(&path, readonly).unwrap();
        assert_eq!(doc.disk_status().unwrap(), DiskStatus::Modified);
        fs::set_permissions(&path, writable).unwrap();
    }

    #[test]
    fn opening_rejects_in_place_edits_and_retries_with_the_new_text() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("note.md");
        fs::write(&path, "原文").unwrap();
        let error = Document::open_with(&path, |file| {
            let text = io::read_to_string(file)?;
            fs::write(&path, "外部更新")?;
            Ok(text)
        })
        .err()
        .unwrap();
        assert!(error.to_string().contains("讀取時檔案已變更"));
        let doc = Document::open(&path).unwrap();
        assert_eq!(doc.text(), "外部更新");
        assert!(doc.matches_disk().unwrap());
    }

    #[test]
    fn invalid_encoding_keeps_original_bytes_and_reports_utf8_requirement() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("note.md");
        for bytes in [b"\xff\xfeA\0".as_slice(), b"prefix\xe4\xb8"] {
            fs::write(&path, bytes).unwrap();
            let error = Document::open(&path).err().unwrap();
            assert_eq!(error.kind(), io::ErrorKind::InvalidData);
            assert!(error.to_string().contains("UTF-8"));
            assert_eq!(fs::read(&path).unwrap(), bytes);
        }
    }

    #[test]
    fn compares_bounded_bytes_across_utf8_and_eof_boundaries() {
        let text = format!("{}🌏\r\n尾", "a".repeat(16 * 1024 - 1));
        let bytes = text.as_bytes();
        assert!(matches_saved(bytes, bytes).unwrap());
        assert!(matches_saved(&b""[..], b"").unwrap());
        assert!(!matches_saved(&bytes[..bytes.len() - 1], bytes).unwrap());
        assert!(!matches_saved(bytes, &bytes[..bytes.len() - 1]).unwrap());
        let mut endless = io::repeat(b'a').take(1_000_000);
        assert!(!matches_saved(&mut endless, b"aaa").unwrap());
        assert_eq!(endless.limit(), 999_996);
    }

    #[test]
    fn preserves_markdown_bytes_across_open_edit_and_undo() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("日記.md");
        for separator in ["\n", "\r\n", "\r"] {
            for bom in ["", "\u{feff}"] {
                for ending in ["", separator] {
                    let body = [
                        "---",
                        "title: '旅程'  # 註解",
                        "---",
                        "# 京都",
                        "",
                        "原段落",
                        "",
                        "{{未知}}  ",
                        "e\u{301}🌏\t  ",
                    ]
                    .join(separator);
                    let original = format!("{bom}{body}{ending}");
                    fs::write(&path, &original).unwrap();
                    let handle = Handle::from_path(&path).unwrap();
                    {
                        let doc = Document::open(&path).unwrap();
                        assert_eq!(doc.text(), original);
                        assert!(doc.matches_disk().unwrap());
                    }
                    assert_eq!(handle, Handle::from_path(&path).unwrap());
                    assert_eq!(fs::read(&path).unwrap(), original.as_bytes());
                    drop(handle);

                    let mut doc = Document::open(&path).unwrap();
                    let edited = original.replace("原段落", "新段落");
                    doc.save(0, 1, edited.clone()).unwrap();
                    assert_eq!(fs::read(&path).unwrap(), edited.as_bytes());
                    doc.save(1, 2, original.clone()).unwrap();
                    drop(doc);
                    assert_eq!(fs::read(&path).unwrap(), original.as_bytes());
                }
            }
        }
    }

    #[test]
    fn identical_save_advances_revision_without_replacing_file() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("undo.md");
        let text = "\u{feff}🌏\r\n第二行  ";
        fs::write(&path, text).unwrap();
        let original = Handle::from_path(&path).unwrap();
        let mut doc = Document::open(&path).unwrap();
        doc.save_with(
            0,
            5,
            text.into(),
            || Ok(()),
            |_, _| panic!("unexpected write"),
        )
        .unwrap();
        assert_eq!(original, Handle::from_path(&path).unwrap());
        assert!(!doc.wrote_at(5));
        assert_eq!(fs::read(&path).unwrap(), text.as_bytes());
        assert!(doc.save(0, 6, "stale".into()).is_err());
        assert!(doc.save(5, 5, text.into()).is_err());
        fs::write(&path, "external").unwrap();
        assert!(doc.save(5, 6, text.into()).is_err());
        assert_eq!(fs::read_to_string(&path).unwrap(), "external");
        fs::write(&path, text).unwrap();
        doc.save(5, 6, "new".into()).unwrap();
        assert!(doc.wrote_at(6));
        doc.save(6, 7, "new".into()).unwrap();
        assert!(doc.wrote_at(6));
        assert!(!doc.wrote_at(7));
        assert!(doc.save(6, 8, "stale".into()).is_err());
        doc.save(7, 8, "latest".into()).unwrap();
        assert!(!doc.wrote_at(6));
        assert!(doc.wrote_at(8));
        assert_eq!(fs::read_to_string(path).unwrap(), "latest");
    }

    #[test]
    fn disk_checks_share_saved_bytes_but_expire_on_save_or_reopen() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("disk.md");
        fs::write(&path, "same").unwrap();
        let mut doc = Document::open(&path).unwrap();
        let old = doc.disk_check();
        assert!(old.is_current(&doc));
        assert!(!old.is_current(&Document::open(&path).unwrap()));
        assert!(Arc::ptr_eq(&old.original, &doc.original));
        doc.save(0, 1, "same".into()).unwrap();
        assert!(!old.is_current(&doc));
        assert!(Arc::ptr_eq(&old.original, &doc.original));
        let unchanged = doc.disk_check();
        doc.save(1, 2, "next".into()).unwrap();
        assert!(!unchanged.is_current(&doc));
        assert_eq!(unchanged.disk_status().unwrap(), DiskStatus::Modified);
        assert_eq!(
            doc.disk_check().disk_status().unwrap(),
            DiskStatus::Unchanged
        );
    }

    #[test]
    fn concurrent_edit_invalidates_a_successful_disk_comparison() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("比較.md");
        fs::write(&path, "原文").unwrap();
        let mut doc = Document::open(&path).unwrap();
        let result =
            doc.original
                .matches_disk_with(&doc.path, &doc.parent_identity, |file, saved| {
                    assert!(matches_saved(file, saved)?);
                    fs::write(&path, "外部編輯")?;
                    Ok(true)
                });
        assert!(result.is_err());
        assert_eq!(doc.disk_status().unwrap(), DiskStatus::Modified);
        assert!(doc.save(0, 1, "本機草稿".into()).is_err());
        assert_eq!(fs::read_to_string(&path).unwrap(), "外部編輯");
        fs::write(&path, "原文").unwrap();
        doc.save(0, 1, "本機草稿".into()).unwrap();
        assert_eq!(doc.disk_status().unwrap(), DiskStatus::Unchanged);
    }

    #[test]
    fn external_binary_or_same_length_change_blocks_save() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("edited.md");
        let mut data = vec![b'x'; 65537];
        fs::write(&path, &data).unwrap();
        let mut doc = Document::open(&path).unwrap();
        for byte in [b'y', 0xff] {
            *data.last_mut().unwrap() = byte;
            fs::write(&path, &data).unwrap();
            assert!(!doc.matches_disk().unwrap());
            assert!(doc.save(0, 1, "mine".into()).is_err());
            assert_eq!(fs::read(&path).unwrap(), data);
        }
    }

    #[test]
    fn saves_in_order_and_protects_external_edits() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("中文.md");
        fs::write(&path, "initial").unwrap();
        let mut doc = Document::open(&path).unwrap();
        doc.save(0, 2, "\u{feff}新版本\r\n".into()).unwrap();
        assert!(doc.save(0, 1, "late".into()).is_err());
        assert!(doc.save(2, 2, "duplicate".into()).is_err());
        assert_eq!(read_note(&path).unwrap(), "\u{feff}新版本\r\n");
        assert!(doc.matches_disk().unwrap());
        fs::write(&path, "external").unwrap();
        assert!(!doc.matches_disk().unwrap());
        assert!(doc.save(2, 3, "retry".into()).is_err());
        assert_eq!(read_note(&path).unwrap(), "external");
        fs::remove_file(&path).unwrap();
        assert!(doc.matches_disk().is_err());
        assert!(doc.save(2, 3, "retry".into()).is_err());
        assert!(!path.exists());
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 0);
    }

    #[cfg(unix)]
    #[test]
    fn rejects_link_swaps_and_read_only_files() {
        use std::os::unix::fs::{PermissionsExt, symlink};
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("note.md");
        let target = dir.path().join("target.md");
        fs::write(&path, "before").unwrap();
        let mut doc = Document::open(&path).unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o400)).unwrap();
        assert!(doc.save(0, 1, "before".into()).is_err());
        assert!(doc.save(0, 1, "after".into()).is_err());
        fs::rename(&path, &target).unwrap();
        symlink(&target, &path).unwrap();
        assert!(Document::open(&path).is_err());
        assert!(doc.save(0, 1, "after".into()).is_err());
        assert_eq!(read_note(&target).unwrap(), "before");
        assert!(path.is_symlink());
    }
}
