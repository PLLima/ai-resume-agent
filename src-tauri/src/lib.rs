pub mod backend;

use backend::BackendProcess;
use std::process::{Command, Stdio};
use tauri::{Manager, RunEvent};

/// Validate that a URL opened from the desktop Studio uses an allowed external scheme
/// (`https://`, `http://`, `mailto:`, or `tel:`) and contains no control characters.
pub fn validate_external_url(raw: &str) -> Result<String, String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Err("Empty URL".to_string());
    }
    if trimmed.chars().any(|ch| ch.is_control() || ch.is_whitespace()) {
        return Err("URL contains invalid control or whitespace characters".to_string());
    }
    let lower = trimmed.to_ascii_lowercase();
    let allowed = lower.starts_with("https://")
        || lower.starts_with("http://")
        || lower.starts_with("mailto:")
        || lower.starts_with("tel:");
    if !allowed {
        return Err("Unsupported URL scheme".to_string());
    }
    Ok(trimmed.to_string())
}

#[tauri::command]
fn open_external_url(url: String) -> Result<(), String> {
    let safe_url = validate_external_url(&url)?;

    #[cfg(target_os = "linux")]
    let mut cmd = {
        let mut c = Command::new("xdg-open");
        c.arg(&safe_url);
        c
    };

    #[cfg(target_os = "macos")]
    let mut cmd = {
        let mut c = Command::new("open");
        c.arg(&safe_url);
        c
    };

    #[cfg(target_os = "windows")]
    let mut cmd = {
        let mut c = Command::new("rundll32");
        c.args(["url.dll,FileProtocolHandler", &safe_url]);
        c
    };

    cmd.stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map(|_| ())
        .map_err(|err| format!("Failed to launch system URL handler: {err}"))
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .manage(BackendProcess::new())
        .invoke_handler(tauri::generate_handler![open_external_url])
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

#[cfg(test)]
mod tests {
    use super::validate_external_url;

    #[test]
    fn allows_safe_external_schemes_and_rejects_unsafe_inputs() {
        assert_eq!(
            validate_external_url("https://github.com/PLLima"),
            Ok("https://github.com/PLLima".to_string())
        );
        assert_eq!(
            validate_external_url("mailto:contact@pllima.com"),
            Ok("mailto:contact@pllima.com".to_string())
        );
        assert_eq!(
            validate_external_url("tel:+330672434611"),
            Ok("tel:+330672434611".to_string())
        );
        assert!(validate_external_url("javascript:alert(1)").is_err());
        assert!(validate_external_url("file:///etc/passwd").is_err());
        assert!(validate_external_url("https://example.com\nrm -rf").is_err());
        assert!(validate_external_url("   ").is_err());
    }
}
