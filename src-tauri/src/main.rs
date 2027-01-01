#![windows_subsystem = "windows"]
use std::io::Write;

#[tauri::command]
fn phase() -> String {
    std::env::var("EXERCISE_PHASE").unwrap()
}

#[tauri::command]
fn receipt(value: String) {
    let mut file =
        std::fs::File::create_new(std::env::current_exe().unwrap().with_extension("json")).unwrap();
    file.write_all(value.as_bytes()).unwrap();
    file.sync_all().unwrap();
}

fn main() {
    if std::env::var("RUNNER_ENVIRONMENT").as_deref() != Ok("github-hosted") {
        return;
    }
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![phase, receipt])
        .run(tauri::generate_context!())
        .unwrap();
}
