pub mod backend;

use backend::BackendProcess;
use tauri::{Manager, RunEvent};

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .manage(BackendProcess::new())
        .setup(|app| {
            let backend = app.state::<BackendProcess>();
            if let Err(err) = backend.start_if_needed() {
                eprintln!("[ai-resume-studio] Warning: {err}");
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building AI Resume Studio Tauri application");

    app.run(|app_handle, event| {
        if matches!(event, RunEvent::Exit) {
            let backend = app_handle.state::<BackendProcess>();
            backend.stop();
        }
    });
}
