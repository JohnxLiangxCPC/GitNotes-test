use same_file::Handle;
use std::{fs, io, path::Path, time::SystemTime};

#[derive(Debug, PartialEq, Eq)]
pub(crate) struct Stamp {
    modified: SystemTime,
    len: u64,
    #[cfg(unix)]
    identity: (u64, u64, i64, i64),
    #[cfg(not(unix))]
    created: Option<SystemTime>,
}

impl Stamp {
    pub(crate) fn file(meta: fs::Metadata) -> Option<Self> {
        if !meta.is_file() {
            return None;
        }
        #[cfg(unix)]
        use std::os::unix::fs::MetadataExt;
        Some(Self {
            modified: meta.modified().ok()?,
            len: meta.len(),
            #[cfg(unix)]
            identity: (meta.dev(), meta.ino(), meta.ctime(), meta.ctime_nsec()),
            #[cfg(not(unix))]
            created: meta.created().ok(),
        })
    }

    pub(crate) fn read_checked(
        &self,
        path: &Path,
        read: impl FnOnce(&fs::File) -> io::Result<String>,
    ) -> Option<String> {
        self.open_checked(path, |handle| read(handle.as_file()))
            .ok()
            .map(|(_, text)| text)
    }

    // The editor retains the very same handle used for reading. A second
    // open could bind the saved text to a different file after a rename.
    pub(crate) fn open_checked<T>(
        &self,
        path: &Path,
        read: impl FnOnce(&Handle) -> io::Result<T>,
    ) -> io::Result<(Handle, T)> {
        let changed = || io::Error::other("讀取時檔案已變更，請重新開啟");
        if path.canonicalize()? != path {
            return Err(changed());
        }
        #[cfg(unix)]
        let file = {
            use rustix::fs::{Mode, OFlags, open};
            // A concurrent replacement with a FIFO must not block the reader.
            fs::File::from(
                open(
                    path,
                    OFlags::RDONLY | OFlags::NOFOLLOW | OFlags::NONBLOCK | OFlags::CLOEXEC,
                    Mode::empty(),
                )
                .map_err(io::Error::from)?,
            )
        };
        #[cfg(not(unix))]
        let file = {
            let mut options = fs::OpenOptions::new();
            #[cfg(windows)]
            {
                use std::os::windows::fs::OpenOptionsExt;
                options.custom_flags(
                    windows_sys::Win32::Storage::FileSystem::FILE_FLAG_OPEN_REPARSE_POINT,
                );
            }
            options.read(true).open(path)?
        };
        let handle = Handle::from_file(file)?;
        let matches = || -> io::Result<()> {
            if Self::file(handle.as_file().metadata()?).as_ref() != Some(self) {
                return Err(changed());
            }
            Ok(())
        };
        matches()?;
        let result = read(&handle)?;
        matches()?;
        if path.canonicalize()? != path
            || Self::file(fs::symlink_metadata(path)?).as_ref() != Some(self)
        {
            return Err(changed());
        }
        #[cfg(not(unix))]
        if handle != Handle::from_path(path)? {
            return Err(changed());
        }
        Ok((handle, result))
    }
}

/// Apply the same file checks to bounded reads outside the full-text index.
pub(crate) fn read_stable(
    path: &Path,
    read: impl FnOnce(&fs::File) -> std::io::Result<String>,
) -> Option<String> {
    Stamp::file(fs::symlink_metadata(path).ok()?)?.read_checked(path, read)
}
