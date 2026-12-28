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

// tauri-plugin-dialog 2.9 on iOS exports Documents/<fileName> via
// UIDocumentPicker. It creates an empty source when the name does not exist.
// Stage the complete file first and never write to the returned provider URL.
pub(super) fn export_copy(
    documents: &Path,
    mut source: impl io::Read + io::Seek,
    suffix: &str,
    present: impl FnOnce(&str) -> io::Result<Option<std::path::PathBuf>>,
) -> io::Result<bool> {
    // Repeated early EOF can make a truncated copy match its source on replay.
    let expected = source.seek(io::SeekFrom::End(0))?;
    source.rewind()?;
    let mut stage = tempfile::Builder::new()
        .prefix("Picker-")
        .rand_bytes(16)
        .suffix(suffix)
        .tempfile_in(documents)?;
    // Never let an unconditional destructor remove another document by name.
    stage.disable_cleanup(true);
    let mut exposed = false;
    let result = (|| -> io::Result<bool> {
        let copied = io::copy(
            &mut io::Read::take(&mut source, expected),
            stage.as_file_mut(),
        )?;
        if copied != expected {
            return Err(io::Error::from(io::ErrorKind::UnexpectedEof));
        }
        stage.as_file().sync_all()?;
        let mut validate = || -> io::Result<()> {
            source.rewind()?;
            verify_copy(stage.path(), stage.as_file())?;
            let input = stage.reopen()?;
            let checked = super::verify_file(input, &mut source).map_err(io::Error::other)?;
            if checked != expected {
                return Err(io::Error::other("匯出副本長度已變更"));
            }
            Ok(())
        };
        validate()?;
        let name = stage
            .path()
            .file_name()
            .and_then(|n| n.to_str())
            .ok_or_else(|| io::Error::other("無效的檔名"))?;
        // The picker can return cancellation or an error after another app
        // edits the same inode. Only discard a copy we can still account for.
        exposed = true;
        let selection = present(name);
        validate()?;
        exposed = false;
        let selected = selection?;
        if let Some(destination) = &selected
            && (destination == stage.path()
                || (destination.canonicalize().ok().as_ref()
                    == Some(&stage.path().canonicalize()?)))
        {
            return Err(io::Error::other("請選擇不同的匯出位置"));
        }
        Ok(selected.is_some())
    })();
    if exposed {
        return Err(io::Error::other("匯出副本已變更或無法核對，已停止清理"));
    }
    verify_copy(stage.path(), stage.as_file())?;
    stage.close()?;
    result
}
