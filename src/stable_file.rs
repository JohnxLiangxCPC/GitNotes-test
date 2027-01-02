use same_file::Handle;
use std::{fs, io, path::Path, time::SystemTime};

/// A long-lived editor or staging record must not keep a Windows parent
/// directory busy. Capture the volume, full file ID and creation time from
/// the original handle, never by reopening the name after a read or save.
#[derive(PartialEq, Eq)]
pub(crate) enum FileIdentity {
    Open(Handle),
    #[cfg(windows)]
    Windows(u64, [u8; 16], u64),
}

impl FileIdentity {
    // Hold the exact staging handle through publication. NTFS can transfer
    // the old name's creation time to a replacement during a rename. Read
    // the final metadata from that handle only. The save already succeeded,
    // so a failed metadata query must keep the handle, not report a failed save.
    pub(crate) fn published(handle: Handle) -> Self {
        #[cfg(windows)]
        if let Ok(Some(id)) = Self::windows_id(&handle) {
            return id;
        }
        Self::Open(handle)
    }

    pub(crate) fn movable(handle: Handle) -> io::Result<Self> {
        #[cfg(windows)]
        if let Some(id) = Self::windows_id(&handle)? {
            return Ok(id);
        }
        Ok(Self::Open(handle))
    }

    #[cfg(windows)]
    fn windows_id(handle: &Handle) -> io::Result<Option<Self>> {
        use std::os::windows::{fs::MetadataExt, io::AsRawHandle};
        use windows_sys::Win32::Foundation::{
            ERROR_INVALID_FUNCTION, ERROR_INVALID_PARAMETER, ERROR_NOT_SUPPORTED,
        };
        use windows_sys::Win32::Storage::FileSystem::{
            FILE_ID_INFO, FileIdInfo, GetFileInformationByHandleEx,
        };
        let file = handle.as_file();
        let mut info = FILE_ID_INFO::default();
        // SAFETY: file remains open and info has the size and alignment
        // required for FileIdInfo throughout the call.
        if unsafe {
            GetFileInformationByHandleEx(
                file.as_raw_handle(),
                FileIdInfo,
                std::ptr::from_mut(&mut info).cast(),
                size_of::<FILE_ID_INFO>() as u32,
            )
        } == 0
        {
            let error = io::Error::last_os_error();
            // Some filesystems cannot supply file IDs. Keep the open
            // handle on those volumes instead of matching by name or size.
            return match error.raw_os_error().map(|code| code as u32) {
                Some(ERROR_INVALID_FUNCTION | ERROR_NOT_SUPPORTED | ERROR_INVALID_PARAMETER) => {
                    Ok(None)
                }
                _ => Err(error),
            };
        }
        if info.FileId.Identifier == [0; 16] {
            return Ok(None);
        }
        Ok(Some(Self::Windows(
            info.VolumeSerialNumber,
            info.FileId.Identifier,
            file.metadata()?.creation_time(),
        )))
    }

    pub(crate) fn matches(&self, other: &Handle) -> io::Result<bool> {
        match self {
            Self::Open(handle) => Ok(handle == other),
            #[cfg(windows)]
            Self::Windows(..) => Ok(Self::windows_id(other)?.as_ref() == Some(self)),
        }
    }

    pub(crate) fn permissions(&self, _path: &Path) -> io::Result<fs::Permissions> {
        match self {
            Self::Open(handle) => Ok(handle.as_file().metadata()?.permissions()),
            #[cfg(windows)]
            Self::Windows(..) => {
                let current = Handle::from_path(_path)?;
                if !self.matches(&current)? {
                    return Err(io::Error::other("筆記已被替換，請重新開啟"));
                }
                Ok(current.as_file().metadata()?.permissions())
            }
        }
    }
}

#[derive(PartialEq, Eq)]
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

    // Return the same handle used for reading. A second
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
