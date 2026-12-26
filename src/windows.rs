use std::fs;
use std::io::Write;

#[test]
fn native_replacement_with_open_reader() {
    let dir = tempfile::tempdir().unwrap();
    let parent = dir.path().canonicalize().unwrap();
    let target = parent.join("open.md");
    fs::write(&target, "original").unwrap();
    let keep = fs::File::open(&target).unwrap();
    let mut staged = tempfile::NamedTempFile::new_in(&parent).unwrap();
    staged.write_all(b"new").unwrap();
    staged.as_file().sync_all().unwrap();
    staged
        .as_file()
        .set_permissions(fs::metadata(&target).unwrap().permissions())
        .unwrap();
    let _handle = staged.as_file().try_clone().unwrap();
    let (handle, source) = staged.keep().unwrap();
    fs::rename(&source, &target).expect("atomic rename over an open note");
    assert_eq!(std::io::read_to_string(keep).unwrap(), "original");
    assert_eq!(fs::read(&target).unwrap(), b"new");
    assert_eq!(handle.metadata().unwrap().len(), 3);
}
