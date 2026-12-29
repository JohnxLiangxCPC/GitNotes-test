//! UIDocumentPicker copy mode imports into the app's temporary directory
//! or Documents/Inbox. Never register a persistent editor path for that copy.
use std::{fs, io, os::unix::fs::MetadataExt, path::Path};

// An import or export path can change while the system picker is open.
// Keep the descriptor alive through removal and reject replacement links.
fn verify_copy(path: &Path, file: &fs::File) -> io::Result<()> {
    let named = fs::symlink_metadata(path)?;
    let opened = file.metadata()?;
    if !named.is_file()
        || named.nlink() != 1
        || (named.dev(), named.ino()) != (opened.dev(), opened.ino())
    {
        return Err(io::Error::other("文件副本已被替換"));
    }
    Ok(())
}

// The directory entry may become a symlink or FIFO after symlink_metadata.
// Reject the former at open time and never wait for a writer on the latter.
fn open_regular(path: &Path) -> io::Result<fs::File> {
    use std::os::unix::fs::OpenOptionsExt;
    let file = fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)?;
    if !file.metadata()?.is_file() {
        return Err(io::Error::other("無效的文件副本"));
    }
    Ok(file)
}

pub(super) fn open_copy(path: &Path, documents: &Path) -> io::Result<fs::File> {
    open_checked_copy(path, documents, None)
}

// A file association is unsolicited. Unlike a copy returned by our picker,
// it must point directly into an OS inbox, never at another temporary file.
pub(crate) fn open_inbox(path: &Path, documents: &Path, bundle: &str) -> io::Result<fs::File> {
    open_checked_copy(path, documents, Some(bundle))
}

fn open_checked_copy(
    path: &Path,
    documents: &Path,
    launch_bundle: Option<&str>,
) -> io::Result<fs::File> {
    let invalid = || io::Error::other("無效的文件副本");
    let canonical = path.canonicalize()?;
    let documents = documents.canonicalize()?;
    let temp = documents.parent().ok_or_else(invalid)?.join("tmp");
    let inbox = documents.join("Inbox");
    if let Some(bundle) = launch_bundle {
        let parent = canonical.parent().ok_or_else(invalid)?;
        if parent != inbox && parent != temp.join(format!("{bundle}-Inbox")) {
            return Err(invalid());
        }
    } else if !canonical.starts_with(temp) && !canonical.starts_with(inbox) {
        return Err(invalid());
    }
    let before = fs::symlink_metadata(path)?;
    if !before.is_file() || before.nlink() != 1 {
        return Err(invalid());
    }
    let file = open_regular(&canonical)?;
    let opened = file.metadata()?;
    if (before.dev(), before.ino()) != (opened.dev(), opened.ino()) {
        return Err(invalid());
    }
    // Unlink the app-owned copy before parsing. Invalid or oversized input
    // must not accumulate in the inbox. The open descriptor stays readable.
    verify_copy(&canonical, &file)?;
    fs::remove_file(&canonical)?;
    Ok(file)
}
