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
#[no_mangle]
pub unsafe extern "C" fn check_import(file: *const c_char, docs: *const c_char) -> i32 {
    match (CStr::from_ptr(file).to_str(), CStr::from_ptr(docs).to_str()) {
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
