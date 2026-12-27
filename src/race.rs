// This test runs only in a disposable fixture created by race.py.
use crate::document::{DiskStatus, Document};
use std::{
    env, fs,
    path::Path,
    time::{Duration, Instant},
};

fn wait_for(marker: &Path) {
    let start = Instant::now();
    while !marker.exists() {
        assert!(
            start.elapsed() < Duration::from_secs(90),
            "missing checkpoint"
        );
        std::thread::sleep(Duration::from_millis(25));
    }
}

#[test]
#[ignore = "race.py supplies the isolated directory and controls both writers"]
fn parallel_save() {
    let root = std::path::PathBuf::from(env::var_os("NOTE_RACE_ROOT").unwrap());
    assert!(root.is_absolute() && root.join("fixture").is_file());
    let case = env::var("NOTE_RACE_CASE").unwrap();
    let path = root.join("notes/競寫 🌱.md");
    let initial = "\u{feff}# 日記  \r\n週一\r\n";
    let other = "\u{feff}# 日記  \r\n週二\r\n";
    let draft = format!(
        "\u{feff}# 日記  \r\n{}🌱\r\n",
        "草稿\t內容  \r\n".repeat(4096)
    );
    let mut doc = Document::open(&path).unwrap();
    assert_eq!(doc.text(), initial);
    if case == "peer" {
        doc.save(0, 1, other.to_owned()).unwrap();
        assert!(doc.wrote_at(1));
        assert_eq!(Document::open(&path).unwrap().text(), other);
    } else {
        let err = doc
            .save_checked(0, 1, draft.clone(), || {
                // Publish the checkpoint only after writing and syncing the stage.
                fs::write(root.join("ready"), b"")?;
                wait_for(&root.join("continue"));
                Ok(())
            })
            .unwrap_err();
        assert!(!doc.wrote_at(1));
        assert_eq!(doc.text(), initial);
        let expected = if matches!(case.as_str(), "native" | "inplace") {
            other
        } else {
            initial
        };
        assert_eq!(fs::read(&path).unwrap(), expected.as_bytes());
        if case == "readonly" {
            assert_eq!(err.kind(), std::io::ErrorKind::PermissionDenied);
            assert_eq!(doc.disk_status().unwrap(), DiskStatus::ReadOnly);
            fs::write(root.join("blocked"), b"").unwrap();
            wait_for(&root.join("restored"));
            doc.save(0, 1, draft.clone()).unwrap();
            assert!(doc.wrote_at(1));
            assert_eq!(Document::open(&path).unwrap().text(), draft);
        } else {
            assert_eq!(doc.disk_status().unwrap(), DiskStatus::Modified);
            assert!(doc.save(0, 1, draft.clone()).is_err());
            assert!(!doc.wrote_at(1));
            let copy = root.join("notes/副本.md");
            fs::File::create_new(&copy).unwrap();
            Document::open(&copy)
                .unwrap()
                .save(0, 1, draft.clone())
                .unwrap();
            assert_eq!(Document::open(&copy).unwrap().text(), draft);
            assert_eq!(Document::open(&path).unwrap().text(), expected);
        }
    }
    eprintln!("verified {case} pid={}", std::process::id());
}
