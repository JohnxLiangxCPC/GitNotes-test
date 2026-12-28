use super::*;

fn save_error(error: std::io::Error) -> String {
    use std::io::ErrorKind;
    match error.kind() {
        ErrorKind::StorageFull | ErrorKind::QuotaExceeded => {
            "儲存空間不足，請釋放空間後重試或另存至其他磁碟".into()
        }
        ErrorKind::ReadOnlyFilesystem => {
            "檔案系統為唯讀，請另存至可寫入的位置或恢復寫入後重試".into()
        }
        ErrorKind::FileTooLarge => {
            "超過系統或磁碟的單檔大小限制，請調整限制或另存至支援較大檔案的磁碟".into()
        }
        ErrorKind::PermissionDenied => {
            if let Some(warning) = error
                .get_ref()
                .and_then(|e| e.downcast_ref::<WriteRestriction>())
            {
                return warning.to_string();
            }
            "無寫入權限，請確認檔案與資料夾權限後重試或另存副本".into()
        }
        _ => error.to_string(),
    }
}

#[cfg(unix)]
fn deny_new_siblings(dir: &Path) -> impl FnOnce() + '_ {
    use std::os::unix::fs::PermissionsExt;
    let original = fs::metadata(dir).unwrap().permissions();
    fs::set_permissions(dir, fs::Permissions::from_mode(0o500)).unwrap();
    move || fs::set_permissions(dir, original).unwrap()
}

#[cfg(windows)]
fn deny_new_siblings(dir: &Path) -> impl FnOnce() + '_ {
    use std::process::Command;
    let output = Command::new("powershell.exe")
        .args([
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "[System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value",
        ])
        .output()
        .unwrap();
    assert!(output.status.success());
    let sid = String::from_utf8(output.stdout).unwrap();
    let sid = sid.trim();
    assert!(sid.starts_with("S-1-") && sid[4..].chars().all(|c| c.is_ascii_digit() || c == '-'));
    // No inheritance. Limit FILE_ADD_FILE denial to this new test folder.
    let acl = move |operation: &str, subject: &str| {
        assert!(
            Command::new("icacls.exe")
                .arg(dir)
                .args([operation, subject])
                .output()
                .unwrap()
                .status
                .success()
        );
    };
    acl("/deny", &format!("*{sid}:(WD)"));
    let subject = format!("*{sid}");
    move || acl("/remove:d", &subject)
}

#[test]
fn denied_staging_preserves_original_and_allows_retry() {
    let temporary = tempfile::tempdir().unwrap();
    let dir = temporary.path().join("測試 notes");
    fs::create_dir(&dir).unwrap();
    let path = dir.join("draft.md");
    let original = "\u{feff}原文  \r\n";
    let updated = format!("{original}新的編輯 📝");
    fs::write(&path, original).unwrap();
    let mut note = Document::open(&path).unwrap();
    let restore = deny_new_siblings(&dir);
    let checked = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        fs::OpenOptions::new().write(true).open(&path).unwrap();
        let probe = dir.join("probe");
        assert_eq!(
            fs::File::create_new(&probe).unwrap_err().kind(),
            io::ErrorKind::PermissionDenied
        );
        let error = note.save(0, 1, updated.clone()).unwrap_err();
        assert_eq!(error.kind(), io::ErrorKind::PermissionDenied);
        assert_eq!(
            save_error(error),
            "無寫入權限，請確認檔案與資料夾權限後重試或另存副本"
        );
        assert_eq!(note.text(), original);
        assert_eq!(fs::read(&path).unwrap(), original.as_bytes());
        assert_eq!(fs::read_dir(&dir).unwrap().count(), 1);
        assert_eq!(note.disk_status().unwrap(), DiskStatus::Unchanged);
    }));
    restore();
    if let Err(e) = checked {
        std::panic::resume_unwind(e);
    }
    note.save(0, 1, updated.clone()).unwrap();
    assert_eq!(Document::open(&path).unwrap().text(), updated);
    assert_eq!(fs::read_dir(&dir).unwrap().count(), 1);
}
