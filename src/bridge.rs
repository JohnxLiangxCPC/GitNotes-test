use super::{document::{DiskStatus, Document}, *};
use std::{process::Command, time::{Duration, Instant}};

#[test]
#[ignore = "requires the native WebView fixture"]
fn editor_to_native_recovery() {
    let (temp, root) = workspace();
    let note = root.join("離線 空格 #%.md");
    let other = root.join("保留.md");
    let original = "\u{feff}# 筆記 🌱  \r\n\r\n原文\r\n\r\n{{未知}} e\u{301}\t  ";
    let edited = original.replace("原文", "新版");
    let draft = original.replace("原文", "草稿");
    let external = original.replace("原文", "外部");
    fs::write(&note, original).unwrap();
    fs::write(&other, "旁邊的筆記").unwrap();

    let exchange = |step: &str, doc: &Document| {
        fs::write(temp.path().join("input"), doc.text()).unwrap();
        let result = temp.path().join(step);
        assert!(!result.exists());
        let mut host = Command::new(std::env::var_os("PROBE").unwrap())
            .arg(temp.path()).arg(step).spawn().unwrap();
        let start = Instant::now();
        loop {
            if let Some(status) = host.try_wait().unwrap() {
                assert!(status.success(), "{step} host failed");
                break;
            }
            if start.elapsed() > Duration::from_secs(45) {
                let _ = host.kill();
                let _ = host.wait();
                panic!("{step} host timed out");
            }
            std::thread::sleep(Duration::from_millis(200));
        }
        println!("{step}: host {} exited", host.id());
        fs::read_to_string(result).unwrap()
    };

    let mut first = Document::open(&note).unwrap();
    let save = exchange("save", &first);
    assert_eq!(save, edited);
    assert_eq!(fs::read(&note).unwrap(), original.as_bytes());
    first.save(0, 1, save).unwrap();
    assert!(first.save(0, 2, original.into()).is_err());
    drop(first);
    assert_eq!(fs::read(&note).unwrap(), edited.as_bytes());
    println!("PASS saved exact bytes and rejected stale revision");
    let mut reopened = Document::open(&note).unwrap();
    let unsaved = exchange("draft", &reopened);
    assert_eq!(unsaved, draft);
    assert_eq!(fs::read(&note).unwrap(), edited.as_bytes());
    let modified = fs::metadata(&note).unwrap().modified().unwrap();
    fs::write(&note, &external).unwrap();
    fs::File::options().write(true).open(&note).unwrap().set_modified(modified).unwrap();
    let metadata = fs::metadata(&note).unwrap();
    assert_eq!(metadata.modified().unwrap(), modified);
    assert_eq!(metadata.len(), edited.len() as u64);
    assert_eq!(reopened.disk_status().unwrap(), DiskStatus::Modified);
    let error = reopened.save(0, 1, unsaved).unwrap_err();
    assert_eq!(error.to_string(), "原檔已被其他程式修改，請另存副本");
    assert_eq!(reopened.text(), edited);
    println!("PASS refused same-size external change at identical mtime");
    let rescue = exchange("rescue", &reopened);
    assert_eq!(rescue, draft);
    let copy = root.join("救援副本.md");
    fs::File::create_new(&copy).unwrap();
    Document::open(&copy).unwrap().save(0, 1, rescue).unwrap();
    assert_eq!(Document::open(&copy).unwrap().text(), draft);
    assert_eq!(fs::read(&note).unwrap(), external.as_bytes());
    assert_eq!(fs::read_to_string(&other).unwrap(), "旁邊的筆記");
    assert_eq!(fs::read_dir(&root).unwrap().count(), 3);
    println!("PASS snapshot and both drafts verified after restart, copy preserved original and neighbour");
}
