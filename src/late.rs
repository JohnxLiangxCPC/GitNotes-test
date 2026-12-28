// Share the same scenarios between the native test harness and the Android Activity.
mod late {
    use super::*;

    fn test_dir() -> io::Result<tempfile::TempDir> {
        #[cfg(target_os = "android")]
        return tempfile::tempdir_in(std::env::var_os("NOTE_PROBE_DIR").unwrap());
        #[cfg(not(target_os = "android"))]
        tempfile::tempdir()
    }

    #[cfg_attr(test, test)]
    pub(super) fn final_stage_comparison_rejects_same_size_rewrite_and_allows_retry() {
        let dir = test_dir().unwrap();
        let path = dir.path().join("late-stage.md");
        fs::write(&path, "before").unwrap();
        let mut doc = Document::open(&path).unwrap();
        let permissions = doc.writable_permissions().unwrap();
        let mut temp = PendingFile::new_in(dir.path()).unwrap();
        let draft = "a".repeat(16 * 1024) + "甲";
        temp.as_file_mut().write_all(draft.as_bytes()).unwrap();
        temp.as_file().sync_all().unwrap();
        let _verified = temp
            .verify_contents(draft.as_bytes(), || doc.verify_save_target(&permissions))
            .unwrap();

        let modified = temp.as_file().metadata().unwrap().modified().unwrap();
        let other = "a".repeat(16 * 1024) + "乙";
        let mut writer = fs::File::options().write(true).open(temp.path()).unwrap();
        writer.write_all(other.as_bytes()).unwrap();
        writer.set_modified(modified).unwrap();
        drop(writer);
        let metadata = temp.as_file().metadata().unwrap();
        assert_eq!(metadata.modified().unwrap(), modified);
        assert_eq!(metadata.len(), draft.len() as u64);
        // Model a filesystem that reports an identical stamp, including
        // ctime, without depending on the clock resolution of the test host.
        let repeated = Stamp::file(metadata).unwrap();
        #[cfg(windows)]
        assert_eq!(_verified, repeated);
        let result = doc.finish_save(temp, repeated, permissions, 1, draft.clone());
        assert_eq!(result.unwrap_err().kind(), io::ErrorKind::InvalidData);
        assert_eq!(fs::read(&path).unwrap(), b"before");
        assert!(!doc.wrote_at(1));
        assert_eq!(doc.text(), "before");
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 1);
        doc.save(0, 1, draft.clone()).unwrap();
        assert_eq!(fs::read(&path).unwrap(), draft.as_bytes());
        assert!(doc.wrote_at(1));
    }

    #[cfg_attr(test, test)]
    pub(super) fn late_in_place_edit_cannot_be_overwritten_at_publication() {
        let dir = test_dir().unwrap();
        let path = dir.path().join("late.md");
        fs::write(&path, "before").unwrap();
        let mut doc = Document::open(&path).unwrap();
        let permissions = doc.writable_permissions().unwrap();
        let mut temp = PendingFile::new_in(dir.path()).unwrap();
        temp.as_file_mut().write_all(b"draft").unwrap();
        temp.as_file().sync_all().unwrap();
        let staged = temp
            .verify_contents(b"draft", || doc.verify_save_target(&permissions))
            .unwrap();

        // The path, file identity, length and mtime all still match.
        let mut other = fs::File::options().write(true).open(&path).unwrap();
        let modified = other.metadata().unwrap().modified().unwrap();
        other.write_all(b"remote").unwrap();
        other.set_modified(modified).unwrap();
        drop(other);
        assert_eq!(fs::metadata(&path).unwrap().modified().unwrap(), modified);
        assert!(doc.same_file_as(&path).unwrap());

        let result = doc.finish_save(temp, staged, permissions, 1, "draft".into());
        assert_eq!(fs::read(&path).unwrap(), b"remote");
        assert!(result.is_err());
        assert!(!doc.wrote_at(1));
        assert_eq!(doc.text(), "before");
        assert_eq!(doc.disk_status().unwrap(), DiskStatus::Modified);
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 1);
        fs::write(&path, "before").unwrap();
        doc.save(0, 1, "draft".into()).unwrap();
        assert_eq!(fs::read(&path).unwrap(), b"draft");
    }

    #[cfg(unix)]
    #[cfg_attr(test, test)]
    pub(super) fn late_permission_change_is_not_reverted_at_publication() {
        use std::os::unix::fs::PermissionsExt;
        let dir = test_dir().unwrap();
        let path = dir.path().join("private.md");
        fs::write(&path, "before").unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o644)).unwrap();
        let mut doc = Document::open(&path).unwrap();
        let permissions = doc.writable_permissions().unwrap();
        let mut temp = PendingFile::new_in(dir.path()).unwrap();
        temp.as_file_mut().write_all(b"draft").unwrap();
        let staged = temp
            .verify_contents(b"draft", || doc.verify_save_target(&permissions))
            .unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();

        let result = doc.finish_save(temp, staged, permissions, 1, "draft".into());
        let mode = || fs::metadata(&path).unwrap().permissions().mode() & 0o777;
        assert_eq!(mode(), 0o600);
        assert_eq!(result.unwrap_err().kind(), io::ErrorKind::PermissionDenied);
        assert_eq!(fs::read(&path).unwrap(), b"before");
        assert!(!doc.wrote_at(1));
        doc.save(0, 1, "draft".into()).unwrap();
        assert_eq!(mode(), 0o600);
    }

    #[cfg_attr(test, test)]
    pub(super) fn late_stage_append_cannot_follow_the_locked_comparison() {
        let dir = test_dir().unwrap();
        let path = dir.path().join("note.md");
        fs::write(&path, "before").unwrap();
        let mut doc = Document::open(&path).unwrap();
        let permissions = doc.writable_permissions().unwrap();
        let mut temp = PendingFile::new_in(dir.path()).unwrap();
        temp.as_file_mut().write_all(b"draft").unwrap();
        let staged = temp
            .verify_contents(b"draft", || doc.verify_save_target(&permissions))
            .unwrap();
        temp.as_file().set_len(6).unwrap();
        let error = doc
            .finish_save(temp, staged, permissions, 1, "draft".into())
            .unwrap_err();
        assert_eq!(error.kind(), io::ErrorKind::InvalidData);
        assert_eq!(fs::read(&path).unwrap(), b"before");
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 1);
        assert!(!doc.wrote_at(1));
        doc.save(0, 1, "draft".into()).unwrap();
    }
}

#[cfg(target_os = "android")]
pub(crate) fn check_late_changes() {
    late::final_stage_comparison_rejects_same_size_rewrite_and_allows_retry();
    late::late_in_place_edit_cannot_be_overwritten_at_publication();
    late::late_permission_change_is_not_reverted_at_publication();
    late::late_stage_append_cannot_follow_the_locked_comparison();
}
