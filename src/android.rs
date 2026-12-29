use crate::document::Document;
use std::{
    fs,
    io::{ErrorKind, Write},
    path::{Path, PathBuf},
    sync::Barrier,
    thread,
    time::Duration,
};

fn note(size: usize) -> String {
    let header = "\u{feff}# 測試 🌿  \r\n";
    format!("{header}{}\r\n", "x".repeat(size - header.len() - 2))
}
fn pending(dir: &Path) -> PathBuf {
    let mut files = fs::read_dir(dir)
        .unwrap()
        .map(|e| e.unwrap().path())
        .filter(|p| p.file_name().unwrap().to_str().unwrap().starts_with(".tmp"));
    let stage = files.next().unwrap();
    assert!(files.next().is_none());
    stage
}

fn prepare(path: &Path) {
    let dir = path.parent().unwrap();
    fs::create_dir(dir).unwrap();
    fs::write(path, "original").unwrap();
    let mut doc = Document::open(path).unwrap();
    let busy = fs::File::options()
        .read(true)
        .write(true)
        .open(path)
        .unwrap();
    busy.try_lock().unwrap();
    assert_eq!(
        doc.save(0, 1, "retry".into()).unwrap_err().kind(),
        ErrorKind::WouldBlock
    );
    assert!(!doc.wrote_at(1));
    assert_eq!(fs::read(path).unwrap(), b"original");
    drop(busy);
    doc.save(0, 1, "retry".into()).unwrap();
    assert!(doc.wrote_at(1));
    let err = doc
        .save_checked(1, 2, "draft".into(), || {
            let stage = pending(dir);
            assert_eq!(fs::read(&stage)?, b"draft");
            let mut writer = fs::File::options().write(true).open(stage)?;
            let before = writer.metadata()?.modified()?;
            writer.write_all(b"other")?;
            writer.set_modified(before)?;
            assert_eq!(writer.metadata()?.modified()?, before);
            Ok(())
        })
        .unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert!(!doc.wrote_at(2));
    assert_eq!(fs::read(path).unwrap(), b"retry");
    doc.save(1, 2, "draft".into()).unwrap();
    assert_eq!(fs::read(path).unwrap(), b"draft");
    for i in 0..8 {
        let pair = [format!("A{i}"), format!("B{i}")];
        let barrier = Barrier::new(2);
        let write = |mut d: Document, index: usize| {
            let result = d.save_checked(0, 1, pair[index].clone(), || {
                barrier.wait();
                Ok(())
            });
            assert_eq!(result.is_ok(), d.wrote_at(1));
            result.is_ok()
        };
        let a = Document::open(path).unwrap();
        let b = Document::open(path).unwrap();
        let winner = thread::scope(|scope| {
            let first = scope.spawn(|| write(a, 0));
            let second = write(b, 1);
            assert_ne!(first.join().unwrap(), second);
            usize::from(second)
        });
        assert_eq!(fs::read_to_string(path).unwrap(), pair[winner]);
        assert_eq!(fs::read_dir(dir).unwrap().count(), 1);
    }
    for size in [100_000, 1_000_000, 10_000_000] {
        let mut d = Document::open(path).unwrap();
        d.save(0, 1, note(size)).unwrap();
        assert!(d.wrote_at(1) && d.matches_disk().unwrap());
        assert_eq!(Document::open(path).unwrap().text(), note(size));
    }
}

fn run(root: &Path, phase: i32) {
    assert!(root.is_absolute());
    let dir = root.join("notes");
    let path = dir.join("note.md");
    let copy = dir.join("copy.md");
    let ready = || fs::write(root.join(format!("ready{phase}")), b"ok").unwrap();
    let original = note(10_000_000);
    let edit = format!("{original}LocalEdit");
    if phase == 1 {
        #[cfg(target_os = "android")]
        crate::document::check_late_changes();
        prepare(&path);
        let mut doc = Document::open(&path).unwrap();
        doc.save_checked(0, 1, edit.clone(), || {
            assert_eq!(fs::read(&path)?, original.as_bytes());
            assert_eq!(fs::read(pending(&dir))?, edit.as_bytes());
            ready();
            thread::sleep(Duration::from_secs(240));
            Err(ErrorKind::TimedOut.into())
        })
        .unwrap();
        unreachable!();
    }
    assert!(phase == 2 || phase == 3);
    let bytes = fs::read_to_string(pending(&dir)).unwrap();
    assert_eq!(bytes, edit);
    assert_eq!(Document::open(&path).unwrap().text(), original);
    if phase == 2 {
        // This probe explicitly supplies the known draft, not automatic recovery.
        fs::File::create_new(&copy).unwrap();
        Document::open(&copy).unwrap().save(0, 1, bytes).unwrap();
    }
    assert_eq!(Document::open(&copy).unwrap().text(), edit);
    assert_eq!(fs::read(pending(&dir)).unwrap(), edit.as_bytes());
    assert_eq!(fs::read(&path).unwrap(), original.as_bytes());
    ready();
}

#[cfg(target_os = "android")]
#[unsafe(no_mangle)]
pub extern "system" fn Java_dev_note_storageprobe_Probe_exercise(
    _env: *mut std::ffi::c_void,
    _class: *mut std::ffi::c_void,
    phase: i32,
) {
    let root = PathBuf::from(std::env::var_os("NOTE_PROBE_DIR").unwrap());
    std::panic::set_hook(Box::new(move |info| {
        let _ = fs::write(root.join("failure"), format!("{:?}", info.location()));
    }));
    crate::mobile::exercise(
        Path::new(&std::env::var_os("NOTE_PROBE_DIR").unwrap()),
        phase,
    );
}

#[cfg(test)]
#[test]
fn interrupted_storage_probe() {
    const KEY: &str = "PROBE_TEST_CHILD_DIR";
    if let Some(root) = std::env::var_os(KEY) {
        run(Path::new(&root), 1);
        unreachable!();
    }
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path().canonicalize().unwrap();
    let mut child = std::process::Command::new(std::env::current_exe().unwrap())
        .args(["--exact", "android::interrupted_storage_probe"])
        .env(KEY, &root)
        .spawn()
        .unwrap();
    for _ in 0..600 {
        if fs::read(root.join("ready1")).unwrap_or_default() == b"ok" {
            break;
        }
        assert!(child.try_wait().unwrap().is_none());
        thread::sleep(Duration::from_millis(100));
    }
    child.kill().unwrap();
    assert!(!child.wait().unwrap().success());
    assert_eq!(fs::read(root.join("ready1")).unwrap(), b"ok");
    run(&root, 2);
    run(&root, 3);
}
