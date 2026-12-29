use tauri::Manager;
#[tauri::command]
fn ready(app: tauri::AppHandle, value: String) {
    assert_eq!(value, "webview");
    let path = app.path().document_dir().unwrap().join("ready.txt");
    std::fs::write(path, std::process::id().to_string()).unwrap();
}

#[tauri::mobile_entry_point]
pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![ready])
        .run(tauri::generate_context!())
        .unwrap();
}
