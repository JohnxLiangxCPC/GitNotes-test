use tauri::Manager;

#[tauri::command]
fn ready(app: tauri::AppHandle, value: String) -> String {
    assert_eq!(value, "webview");
    let path = app.path().app_local_data_dir().unwrap().join("roundtrip");
    let repo = git2::Repository::init(path).unwrap();
    let data = "模擬器測試\n".as_bytes();
    if repo.is_empty().unwrap() {
        let mut tree = repo.treebuilder(None).unwrap();
        tree.insert("test.md", repo.blob(data).unwrap(), 0o100644)
            .unwrap();
        let author = git2::Signature::now("Test", "test@example.org").unwrap();
        repo.commit(
            Some("HEAD"),
            &author,
            &author,
            "Save",
            &repo.find_tree(tree.write().unwrap()).unwrap(),
            &[],
        )
        .unwrap();
        "已寫入".into()
    } else {
        let tree = repo.head().unwrap().peel_to_tree().unwrap();
        let oid = tree.get_path(std::path::Path::new("test.md")).unwrap().id();
        assert_eq!(repo.find_blob(oid).unwrap().content(), data);
        "已讀回".into()
    }
}

#[tauri::command]
fn seen(app: tauri::AppHandle, value: String) {
    let token = format!("{} {value}", std::process::id());
    let file = app.path().document_dir().unwrap().join("checked.txt");
    std::fs::write(file, token).unwrap();
}

#[tauri::mobile_entry_point]
pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![ready, seen])
        .run(tauri::generate_context!())
        .unwrap();
}
