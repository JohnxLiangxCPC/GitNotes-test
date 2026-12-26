//! Keep publication and error cleanup tied to the file we actually opened.
use crate::stable_file::Stamp;
use same_file::Handle;
use std::{
    fs,
    io::{self, Seek},
    path::Path,
};
use tempfile::NamedTempFile;

pub(crate) struct PendingFile {
    file: Option<NamedTempFile>,
    parent_id: String,
}

impl PendingFile {
    pub(crate) fn new_in(parent: &Path) -> io::Result<Self> {
        let parent = parent.join(".").canonicalize()?;
        let parent_id = crate::directory::identity(&parent)?;
        Self::track(NamedTempFile::new_in(&parent)?, parent_id)
    }

    pub(crate) fn new_in_checked(parent: &Path, expected: &str) -> io::Result<Self> {
        if crate::directory::identity(parent)? != expected {
            return Err(io::Error::other("資料夾已被替換，請重新整理工作區後再確認"));
        }
        // Keep the reviewed identity through temporary file creation and publication.
        Self::track(NamedTempFile::new_in(parent)?, expected.to_owned())
    }

    pub(crate) fn reserve(path: &Path) -> io::Result<Self> {
        let parent = path
            .parent()
            .ok_or_else(|| io::Error::other("無效的鎖定位置"))?;
        let parent_id = crate::directory::identity(parent)?;
        let file = fs::File::create_new(path)?;
        let temp = tempfile::TempPath::try_from_path(path.to_owned())?;
        Self::track(NamedTempFile::from_parts(file, temp), parent_id)
    }

    fn track(mut file: NamedTempFile, parent_id: String) -> io::Result<Self> {
        file.disable_cleanup(true);
        let pending = Self {
            file: Some(file),
            parent_id,
        };
        pending.verify()?;
        Ok(pending)
    }

    fn temp(&self) -> &NamedTempFile {
        self.file.as_ref().expect("not yet published")
    }

    pub(crate) fn as_file_mut(&mut self) -> &mut fs::File {
        self.file.as_mut().expect("not yet published").as_file_mut()
    }

    pub(crate) fn as_file(&self) -> &fs::File {
        self.temp().as_file()
    }

    pub(crate) fn parent_id(&self) -> &str {
        &self.parent_id
    }

    pub(crate) fn path(&self) -> &Path {
        self.temp().path()
    }

    pub(crate) fn verify(&self) -> io::Result<()> {
        let path = self.path();
        let parent = path.parent().expect("temporary file has a parent");
        let meta = fs::symlink_metadata(path)?;
        let changed = || io::Error::other("暫存檔案或資料夾已變更，已停止儲存");
        if crate::directory::identity(parent)? != self.parent_id
            || !meta.is_file()
            || Handle::from_path(path)? != Handle::from_file(self.as_file().try_clone()?)?
        {
            return Err(changed());
        }
        #[cfg(unix)]
        {
            use std::os::unix::fs::MetadataExt;
            if meta.nlink() != 1 {
                return Err(changed());
            }
        }
        Ok(())
    }

    pub(crate) fn verify_contents(
        &self,
        expected: &[u8],
        check_target: impl FnOnce() -> io::Result<()>,
    ) -> io::Result<()> {
        self.verify_with(
            |staged| crate::document::matches_saved(staged, expected),
            check_target,
        )
    }

    pub(crate) fn verify_with(
        &self,
        matches: impl Fn(&fs::File) -> io::Result<bool>,
        check_target: impl FnOnce() -> io::Result<()>,
    ) -> io::Result<()> {
        // File identity alone cannot detect an in-place edit. Verify the
        // staged handle with bounded reads, then check its stamp again after
        // any potentially lengthy verification of the destination.
        let changed = || {
            io::Error::new(
                io::ErrorKind::InvalidData,
                "暫存內容已變更，已停止儲存，請重試或另存副本",
            )
        };
        let mut staged = self.as_file();
        let stamp = Stamp::file(staged.metadata()?).ok_or_else(changed)?;
        staged.rewind()?;
        if !matches(staged)? {
            return Err(changed());
        }
        check_target()?;
        self.verify()?;
        if Stamp::file(staged.metadata()?) != Some(stamp) {
            return Err(changed());
        }
        // Windows metadata has no Unix change time. A second writer can
        // preserve the length and restore mtime while the target is checked.
        #[cfg(windows)]
        {
            staged.rewind()?;
            if !matches(staged)? {
                return Err(changed());
            }
        }
        Ok(())
    }

    pub(crate) fn publish(self, destination: &Path, replace: bool) -> io::Result<()> {
        self.publish_open(destination, replace).map(drop)
    }

    pub(crate) fn publish_open(
        mut self,
        destination: &Path,
        replace: bool,
    ) -> io::Result<fs::File> {
        let parent = destination
            .parent()
            .ok_or_else(|| io::Error::other("無效的儲存位置"))?
            .join(".")
            .canonicalize()?;
        if Some(parent.as_path()) != self.path().parent() {
            return Err(io::Error::other("儲存資料夾已變更"));
        }
        self.verify()?;
        #[cfg(windows)]
        if replace {
            // tempfile uses MoveFileExW, which can reject a destination
            // still held by the editor or a disk check. std::fs::rename
            // supports replacing an open file on modern Windows. Clear the
            // temporary attribute first, without giving the extra path
            // ownership of cleanup if either operation fails.
            let mut attributes = tempfile::TempPath::try_from_path(self.path())?;
            attributes.disable_cleanup(true);
            attributes.keep().map_err(|error| error.error)?;
            self.verify()?;
            fs::rename(self.path(), destination)?;
            return Ok(self.file.take().expect("not yet published").into_file());
        }
        let temp = self.file.take().expect("not yet published");
        let result = if replace {
            temp.persist(destination)
        } else {
            temp.persist_noclobber(destination)
        };
        match result {
            Ok(file) => Ok(file),
            Err(error) => {
                self.file = Some(error.file);
                Err(error.error)
            }
        }
    }
}

impl Drop for PendingFile {
    fn drop(&mut self) {
        // Failed writes must not unlink a replacement at the old pathname.
        if self.file.is_some()
            && self.verify().is_ok()
            && let Some(file) = self.file.take()
        {
            let _ = file.close();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn staged_append_during_destination_check_is_rejected() {
        let dir = tempfile::tempdir().unwrap();
        let file = PendingFile::new_in(dir.path()).unwrap();
        let bytes = vec![0xff; 16 * 1024 + 1];
        fs::write(file.path(), &bytes).unwrap();
        let error = file
            .verify_contents(&bytes, || file.as_file().set_len(bytes.len() as u64 + 1))
            .unwrap_err();
        assert_eq!(error.kind(), io::ErrorKind::InvalidData);
        drop(file);
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 0);
    }

    #[cfg(unix)]
    #[test]
    fn changed_link_count_stops_publication_and_cleanup() {
        let dir = tempfile::tempdir().unwrap();
        let file = PendingFile::new_in(dir.path()).unwrap();
        let staged = file.path().to_owned();
        let extra = dir.path().join("extra");
        fs::hard_link(&staged, &extra).unwrap();
        let destination = dir.path().join("copy.md");
        assert!(file.publish(&destination, false).is_err());
        assert!(!destination.exists());
        assert!(staged.exists() && extra.exists());
    }

    #[cfg(unix)]
    #[test]
    fn moved_parent_does_not_authorize_cleanup_at_the_old_path() {
        let dir = tempfile::tempdir().unwrap();
        let parent = dir.path().join("notes");
        fs::create_dir(&parent).unwrap();
        let file = PendingFile::new_in(&parent).unwrap();
        let staged = file.path().to_owned();
        fs::rename(&parent, dir.path().join("moved")).unwrap();
        fs::create_dir(&parent).unwrap();
        fs::write(&staged, "unrelated").unwrap();
        let destination = parent.join("copy.md");
        assert!(file.publish(&destination, false).is_err());
        assert!(!destination.exists());
        assert_eq!(fs::read_to_string(staged).unwrap(), "unrelated");
    }

    #[cfg(windows)]
    #[test]
    fn failed_replacement_removes_only_the_owned_stage() {
        let dir = tempfile::tempdir().unwrap();
        let target = dir.path().join("target.md");
        fs::create_dir(&target).unwrap();
        fs::write(target.join("note.md"), "preserve").unwrap();
        let file = PendingFile::new_in(dir.path()).unwrap();
        let staged = file.path().to_owned();
        assert!(file.publish(&target, true).is_err());
        assert!(!staged.exists());
        assert_eq!(fs::read(target.join("note.md")).unwrap(), b"preserve");
    }

    #[test]
    fn failed_exclusive_publication_only_cleans_owned_files() {
        let dir = tempfile::tempdir().unwrap();
        let target = dir.path().join("copy.md");
        fs::write(&target, "existing").unwrap();
        let file = PendingFile::new_in(dir.path()).unwrap();
        let staged = file.path().to_owned();
        assert_eq!(
            file.publish(&target, false).unwrap_err().kind(),
            io::ErrorKind::AlreadyExists
        );
        assert!(!staged.exists());
        assert_eq!(fs::read_to_string(&target).unwrap(), "existing");
        let file = PendingFile::new_in(dir.path()).unwrap();
        let staged = file.path().to_owned();
        fs::rename(&staged, dir.path().join("moved")).unwrap();
        fs::write(&staged, "replacement").unwrap();
        drop(file);
        assert_eq!(fs::read_to_string(staged).unwrap(), "replacement");
    }
}
