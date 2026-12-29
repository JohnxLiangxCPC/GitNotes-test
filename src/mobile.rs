use crate::document::{DiskStatus, Document};
use std::{fs, path::Path};

// Each pair of calls runs in a new app process. The web content never supplies
// paths. Input and reply are fixed files inside this disposable app's sandbox.
pub fn exercise(dir: &Path, phase: i32) {
    let root = dir.join("工作區 🌱");
    let note = root.join("離線 空格 #%.md");
    let other = root.join("保留.md");
    let copy = root.join("救援副本.md");
    let original = "\u{feff}# 筆記 🌱  \r\n\r\n原文\r\n\r\n{{未知}} e\u{301}\t  ";
    let edited = original.replace("原文", "新版");
    let draft = original.replace("原文", "草稿");
    let external = original.replace("原文", "外部");
    let input = dir.join("input");
    let reply = dir.join("reply");
    if phase == 1 {
        fs::create_dir(&root).unwrap();
        fs::write(&note, original).unwrap();
        fs::write(&other, "旁邊的筆記").unwrap();
    }
    let mut doc = Document::open(&note).unwrap();
    assert_eq!(doc.text(), match phase {
        1 | 2 => original,
        3 | 4 => &edited,
        5 | 6 => &external,
        _ => unreachable!(),
    });
    if phase % 2 == 1 {
        assert!(!reply.exists());
        fs::write(input, doc.text()).unwrap();
        return;
    }
    let body = fs::read_to_string(&reply).unwrap();
    match phase {
        2 => {
            assert_eq!(body, edited);
            doc.save(0, 1, body).unwrap();
            assert!(doc.save(0, 2, original.into()).is_err());
            assert_eq!(fs::read(&note).unwrap(), edited.as_bytes());
        }
        4 => {
            assert_eq!(body, draft);
            let modified = fs::metadata(&note).unwrap().modified().unwrap();
            fs::write(&note, &external).unwrap();
            fs::File::options().write(true).open(&note).unwrap().set_modified(modified).unwrap();
            let current = fs::metadata(&note).unwrap();
            assert_eq!(current.modified().unwrap(), modified);
            assert_eq!(current.len(), edited.len() as u64);
            assert_eq!(doc.disk_status().unwrap(), DiskStatus::Modified);
            let error = doc.save(0, 1, body).unwrap_err();
            assert_eq!(error.to_string(), "原檔已被其他程式修改，請另存副本");
            assert_eq!(fs::read(&note).unwrap(), external.as_bytes());
        }
        6 => {
            assert_eq!(body, draft);
            fs::File::create_new(&copy).unwrap();
            Document::open(&copy).unwrap().save(0, 1, body).unwrap();
            assert_eq!(Document::open(&copy).unwrap().text(), draft);
            assert_eq!(fs::read(&note).unwrap(), external.as_bytes());
            assert_eq!(fs::read_dir(&root).unwrap().count(), 3);
        }
        _ => unreachable!(),
    }
    assert_eq!(fs::read_to_string(other).unwrap(), "旁邊的筆記");
    // No exchange files are carried over to the next launch.
    fs::remove_file(reply).unwrap();
    fs::remove_file(input).unwrap();
}

#[cfg(target_os = "ios")]
#[unsafe(no_mangle)]
pub unsafe extern "C" fn mobile_exercise(dir: *const std::ffi::c_char, step: i32) {
    // Called synchronously with Swift's withCString inside the test app.
    let root = unsafe { std::ffi::CStr::from_ptr(dir) }.to_str().unwrap();
    let failure = Path::new(root).join("failure");
    std::panic::set_hook(Box::new(move |info| {
        let _ = fs::write(&failure, format!("{:?}", info.location()));
    }));
    exercise(Path::new(root), step);
}
