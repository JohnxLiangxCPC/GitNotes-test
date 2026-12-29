#[allow(dead_code)]
mod import;
use std::{io::Read, path::Path};

const NOTES: [&str; 2] = ["\u{feff}# 中文 📝  \r\n第二行\r\n", "# 筆記2\n\n🚲\n"];

fn check(file: &Path, docs: &Path, sequence: usize) -> &'static str {
    let mut copy = match import::open_inbox(file, docs, "org.example.Picker") {
        Ok(f) => f,
        Err(_) => return "rejected",
    };
    if !matches!(file.symlink_metadata(), Err(e) if e.kind() == std::io::ErrorKind::NotFound) {
        return "leak";
    }
    let mut text = String::new();
    if copy.read_to_string(&mut text).is_err() || NOTES.get(sequence) != Some(&text.as_str()) {
        return "wrong-bytes";
    }
    if file.parent().unwrap().ends_with("Inbox") {
        "documents"
    } else {
        "tmp"
    }
}

#[cfg(target_os = "ios")]
#[no_mangle]
pub extern "C" fn run_receiver() {
    use std::{fs::OpenOptions, io::Write};
    use tao::{
        event::Event,
        event_loop::{ControlFlow, EventLoop},
        window::WindowBuilder,
    };
    let docs = Path::new(&std::env::var_os("HOME").unwrap()).join("Documents");
    let mut log = OpenOptions::new()
        .append(true)
        .create(true)
        .open(docs.join("events"))
        .unwrap();
    let events = EventLoop::new();
    let window = WindowBuilder::new().build(&events).unwrap();
    let mut sequence = 0;
    writeln!(log, "start {}", std::process::id()).unwrap();
    events.run(move |event, _, flow| {
        let _ = &window;
        *flow = ControlFlow::Wait;
        if let Event::Opened { urls } = event {
            let status = match urls.as_slice() {
                [url]
                    if url.scheme() == "file"
                        && url.host().is_none()
                        && url.query().is_none()
                        && url.fragment().is_none() =>
                {
                    match url.to_file_path() {
                        Ok(path) => check(&path, &docs, sequence),
                        Err(_) => "bad-path",
                    }
                }
                _ => "bad-urls",
            };
            writeln!(log, "open {sequence} {status}").unwrap();
            log.sync_all().unwrap();
            sequence += 1;
        }
    })
}

#[test]
fn inbox_only() {
    use std::fs;
    let root = std::env::temp_dir().join(format!("inbox-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let docs = root.join("Documents");
    fs::create_dir_all(docs.join("Inbox")).unwrap();
    let inbox = root.join("tmp/org.example.Picker-Inbox");
    fs::create_dir_all(&inbox).unwrap();
    let original = docs.join("Original.md");
    fs::write(&original, NOTES[0]).unwrap();
    assert_eq!(check(&original, &docs, 0), "rejected");
    let first = inbox.join("一 #.md");
    fs::copy(&original, &first).unwrap();
    assert_eq!(check(&first, &docs, 0), "tmp");
    let second = docs.join("Inbox/二 #.markdown");
    fs::write(&second, NOTES[1]).unwrap();
    assert_eq!(check(&second, &docs, 1), "documents");
    assert_eq!(fs::read(&original).unwrap(), NOTES[0].as_bytes());
    fs::remove_dir_all(root).unwrap();
}
