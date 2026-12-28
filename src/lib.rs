#[allow(dead_code)]
mod import;

use std::{ffi::CStr, io::Read, os::raw::c_char, path::Path};

const EXPECTED: &str = "\u{feff}# 中文 📝  \r\n第二行\r\n";

fn check(path: &Path, documents: &Path) -> i32 {
    let mut input = match import::open_copy(path, documents) {
        Ok(input) => input,
        Err(_) => return 1,
    };
    if !matches!(path.symlink_metadata(), Err(e) if e.kind() == std::io::ErrorKind::NotFound) {
        return 2;
    }
    let mut bytes = Vec::new();
    if input.read_to_end(&mut bytes).is_err() || bytes != EXPECTED.as_bytes() {
        return 3;
    }
    0
}

/// # Safety
/// The test passes live null-terminated paths from withCString.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn check_import(file: *const c_char, docs: *const c_char) -> i32 {
    match unsafe { (CStr::from_ptr(file).to_str(), CStr::from_ptr(docs).to_str()) } {
        (Ok(path), Ok(root)) => check(Path::new(path), Path::new(root)),
        _ => 4,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn only_read_the_disposable_copy() {
        let root = std::env::temp_dir().join(format!("picker-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let docs = root.join("Documents");
        let inbox = root.join("tmp/Picker-Inbox");
        fs::create_dir(&docs).unwrap();
        fs::create_dir_all(&inbox).unwrap();
        let original = docs.join("original.md");
        let copy = inbox.join("Probe.md");
        fs::write(&original, EXPECTED).unwrap();
        assert_eq!(check(&original, &docs), 1);
        fs::copy(&original, &copy).unwrap();
        assert_eq!(check(&copy, &docs), 0);
        assert_eq!(fs::read(&original).unwrap(), EXPECTED.as_bytes());
        fs::remove_dir_all(root).unwrap();
    }
}

// The standalone fixture has only a small, known payload and a local regular file.
fn verify_file(file: std::fs::File, mut expected: impl Read) -> Result<u64, String> {
    let mut want = Vec::new();
    let mut got = Vec::new();
    expected.read_to_end(&mut want).map_err(|e| e.to_string())?;
    file.take(want.len() as u64 + 1)
        .read_to_end(&mut got)
        .map_err(|e| e.to_string())?;
    if want != got {
        return Err("staged bytes differ".into());
    }
    Ok(want.len() as u64)
}

const EDITED: &str = "\u{feff}# 中文 📝  \r\n第二行\r\n加寫一行 / ok\r\n";

fn export(
    docs: &Path,
    present: impl FnOnce(&str) -> std::io::Result<Option<std::path::PathBuf>>,
) -> i32 {
    let result = import::export_copy(docs, std::io::Cursor::new(EDITED), ".md", present);
    if !std::fs::read_dir(docs).is_ok_and(|mut entries| {
        entries.all(|e| e.is_ok_and(|e| !e.file_name().to_string_lossy().starts_with("Picker-")))
    }) {
        return 3;
    }
    match result {
        Ok(false) => 0,
        Ok(true) => 1,
        Err(_) => 2,
    }
}

/// # Safety
/// The caller keeps the directory and callback context alive until return.
/// A non-null callback result is a path allocated by strdup.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn check_export(
    docs: *const c_char,
    context: *mut libc::c_void,
    choose: extern "C" fn(*mut libc::c_void, *const c_char) -> *mut c_char,
) -> i32 {
    let Ok(docs) = unsafe { CStr::from_ptr(docs) }.to_str() else {
        return 4;
    };
    export(Path::new(docs), |name| {
        let name = std::ffi::CString::new(name)?;
        let dest = choose(context, name.as_ptr());
        if dest.is_null() {
            return Ok(None);
        }
        let value = unsafe { CStr::from_ptr(dest) }.to_owned();
        unsafe { libc::free(dest.cast()) };
        let path = std::path::PathBuf::from(value.into_string().map_err(std::io::Error::other)?);
        if !path.is_absolute() {
            return Err(std::io::Error::other("unexpected URL"));
        }
        Ok(Some(path))
    })
}

#[test]
fn cancel_then_export() {
    let app = tempfile::tempdir().unwrap();
    let provider = tempfile::tempdir().unwrap();
    assert_eq!(
        export(app.path(), |name| {
            assert_eq!(std::fs::read(app.path().join(name))?, EDITED.as_bytes());
            Ok(None)
        }),
        0
    );
    let dest = provider.path().join("copy.md");
    assert_eq!(
        export(app.path(), |name| {
            std::fs::copy(app.path().join(name), &dest)?;
            Ok(Some(dest.clone()))
        }),
        1
    );
    assert_eq!(std::fs::read(dest).unwrap(), EDITED.as_bytes());
    assert_eq!(std::fs::read_dir(app.path()).unwrap().count(), 0);
}
