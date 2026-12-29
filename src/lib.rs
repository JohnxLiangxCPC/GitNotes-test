#![cfg(any(test, target_os = "android", target_os = "ios"))]

#[cfg(any(target_os = "android", all(test, target_os = "linux")))]
mod android;

mod directory;
mod stable_file;

use stable_file::{Stamp, read_stable};
use std::{fs, io::Read, path::Path};

fn workspace() -> (tempfile::TempDir, std::path::PathBuf) {
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path().canonicalize().unwrap().join("工作區 🌱");
    fs::create_dir(&root).unwrap();
    (temp, root)
}

fn load(path: &Path) -> Option<String> {
    read_stable(path, |mut file| {
        let mut text = String::new();
        file.read_to_string(&mut text)?;
        Ok(text)
    })
}

#[test]
fn unicode_bom_crlf_and_trailing_spaces_survive_reopen() {
    let (_temp, root) = workspace();
    let note = root.join("日記.md");
    let body = "\u{feff}# 筆記 🌱  \r\n\t第二行\r\n";
    fs::write(&note, body).unwrap();
    assert_eq!(load(&note).as_deref(), Some(body));
    assert_eq!(fs::read(&note).unwrap(), body.as_bytes());
    assert!(load(&root).is_none());
    assert!(directory::identity(&note).is_err());
}

#[test]
fn reject_replacement_during_read_with_same_length_and_mtime() {
    let (_temp, root) = workspace();
    let note = root.join("note.md");
    let previous = root.join("previous.md");
    fs::write(&note, b"old").unwrap();
    let modified = fs::metadata(&note).unwrap().modified().unwrap();
    let mut switched = false;
    let result = read_stable(&note, |mut file| {
        let mut text = String::new();
        file.read_to_string(&mut text)?;
        fs::rename(&note, &previous)?;
        fs::write(&note, b"new")?;
        fs::File::options()
            .write(true)
            .open(&note)?
            .set_modified(modified)?;
        switched = true;
        Ok(text)
    });
    assert!(switched, "fixture did not replace the open file");
    assert!(result.is_none());
    assert_eq!(load(&note).as_deref(), Some("new"));
    assert_eq!(load(&previous).as_deref(), Some("old"));
}

#[test]
fn stale_stamp_cannot_read_a_larger_file() {
    let (_temp, root) = workspace();
    let note = root.join("note.md");
    fs::write(&note, b"old").unwrap();
    let stamp = Stamp::file(fs::symlink_metadata(&note).unwrap()).unwrap();
    fs::write(&note, b"new text").unwrap();
    assert!(
        stamp
            .read_checked(&note, |_| panic!("stale callback"))
            .is_none()
    );
    assert_eq!(load(&note).as_deref(), Some("new text"));
}

#[test]
fn replaced_workspace_does_not_inherit_identity() {
    let (_temp, root) = workspace();
    let before = directory::identity(&root).unwrap();
    fs::write(root.join("note.md"), b"saved").unwrap();
    assert_eq!(directory::identity(&root).unwrap(), before);
    let moved = root.with_file_name("previous");
    fs::rename(&root, &moved).unwrap();
    fs::create_dir(&root).unwrap();
    assert_ne!(directory::identity(&root).unwrap(), before);
    assert_eq!(fs::read(moved.join("note.md")).unwrap(), b"saved");
}

// The harness opens only standalone notes. A workspace or Git write must
// fail the test instead of silently bypassing a production lock.
#[allow(dead_code)]
mod document {
    include!("document.rs");
    include!("restart.rs");
    include!("late.rs");
    #[cfg(all(test, any(windows, target_os = "macos", target_os = "linux", target_os = "ios")))]
    mod permissions {
        include!("permissions.rs");
    }
}
#[allow(dead_code)]
mod pending_file;

fn read_note(path: &Path) -> std::io::Result<String> {
    fs::read_to_string(path)
}

mod workspace {
    pub(crate) mod git {
        pub(crate) enum SyncGuard {}
        pub(crate) fn lock_workspace_write(
            _: &std::path::Path,
            _: &str,
        ) -> std::io::Result<Option<SyncGuard>> {
            panic!("workspace locking is outside this standalone test");
        }
    }
}

#[cfg(windows)]
mod windows;

#[cfg(test)]
mod race;

#[test]
fn both_checks_start_at_offset_zero_even_on_identical_metadata() {
    use std::cell::Cell;
    use std::io::{ErrorKind, Seek};
    let dir = tempfile::tempdir().unwrap();
    let stage = pending_file::PendingFile::new_in(dir.path()).unwrap();
    let input = "驗證🔒".repeat(4097).into_bytes();
    fs::write(stage.path(), &input).unwrap();
    let step = Cell::new(0);
    let result = stage.verify_with(
        |mut reader| {
            assert_eq!(reader.stream_position()?, 0);
            let mut actual = Vec::new();
            reader.read_to_end(&mut actual)?;
            assert_eq!(actual, input);
            match step.get() {
                0 => {
                    step.set(1);
                    Ok(true)
                }
                2 => {
                    step.set(3);
                    Ok(false)
                }
                _ => panic!("comparison in the wrong order"),
            }
        },
        || {
            assert_eq!(step.replace(2), 1);
            Ok(())
        },
    );
    assert_eq!(result.unwrap_err().kind(), ErrorKind::InvalidData);
    assert_eq!(step.get(), 3);
    drop(stage);
    assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 0);
}

#[cfg(test)]
mod bridge;

#[cfg(any(target_os = "android", target_os = "ios"))]
mod mobile;
