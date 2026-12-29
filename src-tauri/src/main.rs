use std::{fs, path::PathBuf, sync::Mutex};
use tauri::{Manager, State, ipc::Channel};

#[derive(Default)]
struct Inbox {
    listener: Option<Channel<()>>,
    pending: Option<PathBuf>,
    opened: Option<PathBuf>,
    count: usize,
    ready: bool,
    at_ready: bool,
    notified: bool,
}

#[tauri::command]
fn watch(state: State<Mutex<Inbox>>, listener: Channel<()>) -> bool {
    let mut inbox = state.lock().unwrap();
    inbox.listener = Some(listener);
    inbox.pending.is_some()
}

#[tauri::command]
fn take(state: State<Mutex<Inbox>>) -> String {
    let mut inbox = state.lock().unwrap();
    assert!(inbox.opened.is_none());
    let path = inbox.pending.take().unwrap();
    let text = fs::read_to_string(&path).unwrap();
    inbox.opened = Some(path);
    text
}

#[tauri::command]
fn confirm(app: tauri::AppHandle, state: State<Mutex<Inbox>>, text: String, edited: String) {
    let mut inbox = state.lock().unwrap();
    let path = inbox.opened.take().unwrap();
    assert_eq!(text.as_bytes(), fs::read(&path).unwrap());
    inbox.count += 1;
    let folder = path.parent().unwrap();
    let name = std::path::Path::new(path.file_name().unwrap());
    let repo = git2::Repository::open(folder).unwrap();
    let parent = repo.head().unwrap().peel_to_commit().unwrap();
    let blob = parent.tree().unwrap().get_path(name).unwrap().id();
    assert_eq!(repo.find_blob(blob).unwrap().content(), text.as_bytes());
    let mut tip = parent.id();
    if edited != text {
        assert_eq!(inbox.count, 2);
        assert_eq!(parent.parent_count(), 0);
        assert!(matches!(
            text.as_str(),
            "\u{feff}# 海風\r\n😀  \r\n" | "# 星光\n\ne\u{301} ✨\t  "
        ));
        assert_eq!(edited, text.replace("海風", "晴天").replace("星光", "晴天"));
        fs::write(&path, edited.as_bytes()).unwrap();
        let mut index = repo.index().unwrap();
        index.add_path(name).unwrap();
        index.write().unwrap();
        let tree = repo.find_tree(index.write_tree().unwrap()).unwrap();
        let author = git2::Signature::now("Example", "example@example.org").unwrap();
        tip = repo
            .commit(
                Some("HEAD"),
                &author,
                &author,
                "Update second note",
                &tree,
                &[&parent],
            )
            .unwrap();
    }
    let digest = openssl::sha::sha256(edited.as_bytes());
    let record = serde_json::json!({
        "tip": tip.to_string(), "sha256": digest, "ssl": openssl::version::version(),
        "pid": std::process::id(), "urls": [path], "after_ready": inbox.at_ready,
        "channel": inbox.notified, "text": text,
    });
    let dir = std::env::current_exe()
        .unwrap()
        .ancestors()
        .nth(4)
        .unwrap()
        .to_owned();
    let tmp = dir.join("receipt.tmp");
    fs::write(&tmp, record.to_string()).unwrap();
    fs::rename(tmp, dir.join(format!("receipt-{}.json", inbox.count))).unwrap();
    let done = inbox.count == 2;
    drop(inbox);
    if done {
        app.exit(0);
    }
}

fn main() {
    tauri::Builder::default()
        .manage(Mutex::new(Inbox::default()))
        .invoke_handler(tauri::generate_handler![watch, take, confirm])
        .build(tauri::generate_context!())
        .unwrap()
        .run(|app, event| {
            let state = app.state::<Mutex<Inbox>>();
            match event {
                tauri::RunEvent::Ready => state.lock().unwrap().ready = true,
                tauri::RunEvent::Opened { urls } => {
                    assert_eq!(urls.len(), 1);
                    let url = &urls[0];
                    assert_eq!(url.scheme(), "file");
                    assert!(
                        url.host().is_none() && url.query().is_none() && url.fragment().is_none()
                    );
                    let path = url.to_file_path().unwrap();
                    let exe = std::env::current_exe().unwrap();
                    let dir = exe.ancestors().nth(4).unwrap();
                    assert_eq!(
                        path.parent().unwrap().canonicalize().unwrap(),
                        dir.join("notes").canonicalize().unwrap()
                    );
                    assert!(matches!(
                        path.extension().and_then(|s| s.to_str()),
                        Some("md" | "markdown")
                    ));
                    assert!(fs::symlink_metadata(&path).unwrap().is_file());
                    let mut inbox = state.lock().unwrap();
                    assert!(inbox.pending.replace(path).is_none());
                    inbox.at_ready = inbox.ready;
                    inbox.notified = inbox.listener.is_some();
                    let sender = inbox.listener.clone();
                    drop(inbox);
                    if let Some(channel) = sender {
                        channel.send(()).unwrap();
                    }
                }
                _ => {}
            }
        });
}
