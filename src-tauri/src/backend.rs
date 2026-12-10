use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

#[cfg(unix)]
use std::os::unix::process::CommandExt;

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

#[cfg(unix)]
unsafe extern "C" {
    fn kill(pid: i32, sig: i32) -> i32;
}

#[cfg(unix)]
const SIGTERM: i32 = 15;
#[cfg(unix)]
const SIGKILL: i32 = 9;

pub const BACKEND_HOST: &str = "127.0.0.1";
pub const BACKEND_PORT: u16 = 8000;
const HEALTH_CONNECT_TIMEOUT: Duration = Duration::from_millis(250);

/// Locate the project root containing `src/api/app.py` by walking up from `start_dir`.
pub fn resolve_project_root(start_dir: &Path) -> Option<PathBuf> {
    let mut cursor = Some(start_dir);
    while let Some(dir) = cursor {
        if dir.join("src").join("api").join("app.py").is_file() {
            return Some(dir.to_path_buf());
        }
        cursor = dir.parent();
    }
    None
}

/// Prefer the repository's `.venv` Python interpreter (Unix or Windows), falling
/// back cleanly to the system Python binary on `PATH`.
pub fn resolve_python_executable(project_root: &Path) -> PathBuf {
    let unix_venv = project_root.join(".venv").join("bin").join("python");
    if unix_venv.is_file() {
        return unix_venv;
    }

    let windows_venv = project_root
        .join(".venv")
        .join("Scripts")
        .join("python.exe");
    if windows_venv.is_file() {
        return windows_venv;
    }

    if cfg!(target_os = "windows") {
        PathBuf::from("python")
    } else {
        PathBuf::from("python3")
    }
}

/// Build arguments to run the FastAPI backend bound strictly to localhost.
/// Enables `--reload --reload-dir src` in development builds so Python edits
/// take effect immediately alongside Vite HMR.
pub fn build_uvicorn_args(host: &str, port: u16, reload: bool) -> Vec<String> {
    let mut args = vec![
        "-m".to_string(),
        "uvicorn".to_string(),
        "src.api.app:app".to_string(),
        "--host".to_string(),
        host.to_string(),
        "--port".to_string(),
        port.to_string(),
    ];
    if reload {
        args.push("--reload".to_string());
        args.push("--reload-dir".to_string());
        args.push("src".to_string());
    }
    args
}

/// Perform a short TCP reachability check to detect an already-running backend.
pub fn is_backend_reachable(addr: SocketAddr) -> bool {
    TcpStream::connect_timeout(&addr, HEALTH_CONNECT_TIMEOUT).is_ok()
}

/// Owns the optional child process handle for the local Python FastAPI server.
#[derive(Default)]
pub struct BackendProcess {
    child: Mutex<Option<Child>>,
}

impl BackendProcess {
    pub fn new() -> Self {
        Self {
            child: Mutex::new(None),
        }
    }

    /// Start the local FastAPI server if port 8000 is not already serving requests.
    /// Returns `Ok(true)` when a new child process was spawned, or `Ok(false)` when
    /// reusing an already-running backend.
    pub fn start_if_needed(&self) -> Result<bool, String> {
        let addr: SocketAddr = format!("{BACKEND_HOST}:{BACKEND_PORT}")
            .parse()
            .map_err(|err| format!("Invalid backend address: {err}"))?;

        if is_backend_reachable(addr) {
            return Ok(false);
        }

        let project_root = std::env::current_dir()
            .ok()
            .and_then(|cwd| resolve_project_root(&cwd))
            .or_else(|| {
                std::env::current_exe()
                    .ok()
                    .and_then(|exe| exe.parent().and_then(resolve_project_root))
            })
            .ok_or_else(|| {
                "Could not locate project root containing src/api/app.py".to_string()
            })?;

        let python_bin = resolve_python_executable(&project_root);
        let args = build_uvicorn_args(BACKEND_HOST, BACKEND_PORT, cfg!(debug_assertions));

        let mut command = Command::new(&python_bin);
        command
            .args(&args)
            .current_dir(&project_root)
            .stdin(Stdio::null())
            .stdout(Stdio::inherit())
            .stderr(Stdio::inherit());

        #[cfg(unix)]
        {
            // Place uvicorn --reload and its spawned worker fork into a dedicated
            // process group so stop() terminates the entire tree without leaving
            // stale orphaned workers holding port 8000.
            command.process_group(0);
        }

        #[cfg(target_os = "windows")]
        {
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            command.creation_flags(CREATE_NO_WINDOW);
        }

        let spawned = command.spawn().map_err(|err| {
            format!(
                "Failed to spawn FastAPI backend using '{}': {err}",
                python_bin.display()
            )
        })?;

        let mut guard = self
            .child
            .lock()
            .map_err(|_| "BackendProcess lock poisoned".to_string())?;
        *guard = Some(spawned);
        Ok(true)
    }

    /// Terminate and reap the managed FastAPI child process tree if this app spawned it.
    pub fn stop(&self) {
        if let Ok(mut guard) = self.child.lock() {
            if let Some(mut child) = guard.take() {
                terminate_process_tree(&mut child);
            }
        }
    }
}

/// Terminate both the root process and any worker children (such as uvicorn --reload forks).
fn terminate_process_tree(child: &mut Child) {
    #[cfg(unix)]
    {
        let pgid = child.id() as i32;
        if pgid > 0 {
            // SAFETY: Standard POSIX kill(-pgid, sig) targeting the dedicated
            // process group created via CommandExt::process_group(0).
            unsafe {
                kill(-pgid, SIGTERM);
            }
            let deadline = Instant::now() + Duration::from_millis(400);
            let mut root_exited = false;
            while Instant::now() < deadline {
                if !root_exited && matches!(child.try_wait(), Ok(Some(_))) {
                    root_exited = true;
                }
                let group_alive = unsafe { kill(-pgid, 0) } == 0;
                if root_exited && !group_alive {
                    return;
                }
                std::thread::sleep(Duration::from_millis(20));
            }
            unsafe {
                kill(-pgid, SIGKILL);
            }
        }
    }

    #[cfg(target_os = "windows")]
    {
        let pid = child.id().to_string();
        let _ = Command::new("taskkill")
            .args(["/F", "/T", "/PID", &pid])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
    }

    let _ = child.kill();
    let _ = child.wait();
}

impl Drop for BackendProcess {
    fn drop(&mut self) {
        self.stop();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::net::TcpListener;
    use std::sync::Mutex;
    use std::time::{SystemTime, UNIX_EPOCH};

    // Prevents fork()-before-exec() in subprocess tests from briefly holding a
    // CLOEXEC duplicate of an ephemeral TcpListener fd in parallel test threads.
    static SUBPROCESS_FD_LOCK: Mutex<()> = Mutex::new(());

    fn make_temp_dir(label: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("system clock after epoch")
            .as_nanos();
        let path = std::env::temp_dir().join(format!("ai-resume-tauri-{label}-{nanos}"));
        fs::create_dir_all(&path).expect("create temp dir");
        path
    }

    #[test]
    fn resolves_project_root_from_nested_directories() {
        let root = make_temp_dir("root");
        let app_py = root.join("src").join("api").join("app.py");
        fs::create_dir_all(app_py.parent().expect("parent")).expect("create src/api");
        fs::write(&app_py, "# app").expect("write app.py");

        let nested = root.join("src-tauri").join("target").join("debug");
        fs::create_dir_all(&nested).expect("create nested");

        assert_eq!(resolve_project_root(&root), Some(root.clone()));
        assert_eq!(resolve_project_root(&nested), Some(root.clone()));

        let unrelated = make_temp_dir("unrelated");
        assert_eq!(resolve_project_root(&unrelated), None);

        let _ = fs::remove_dir_all(&root);
        let _ = fs::remove_dir_all(&unrelated);
    }

    #[test]
    fn resolves_venv_python_when_present_and_falls_back_otherwise() {
        let root = make_temp_dir("venv");
        let fallback = resolve_python_executable(&root);
        if cfg!(target_os = "windows") {
            assert_eq!(fallback, PathBuf::from("python"));
        } else {
            assert_eq!(fallback, PathBuf::from("python3"));
        }

        let unix_python = root.join(".venv").join("bin").join("python");
        fs::create_dir_all(unix_python.parent().expect("parent")).expect("create .venv/bin");
        fs::write(&unix_python, "").expect("create fake python");
        assert_eq!(resolve_python_executable(&root), unix_python);

        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn builds_localhost_uvicorn_args() {
        assert_eq!(
            build_uvicorn_args("127.0.0.1", 8000, false),
            vec![
                "-m",
                "uvicorn",
                "src.api.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
            ]
        );
        assert_eq!(
            build_uvicorn_args("127.0.0.1", 8000, true),
            vec![
                "-m",
                "uvicorn",
                "src.api.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
                "--reload",
                "--reload-dir",
                "src",
            ]
        );
    }

    #[test]
    fn detects_listening_and_closed_tcp_sockets() {
        let _guard = SUBPROCESS_FD_LOCK.lock().expect("acquire test lock");
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind ephemeral port");
        let addr = listener.local_addr().expect("local addr");
        assert!(is_backend_reachable(addr));
        drop(listener);
        assert!(!is_backend_reachable(addr));
    }

    #[cfg(unix)]
    #[test]
    fn terminates_entire_unix_process_group_including_grandchild_workers() {
        use std::io::{BufRead, Read};

        let _guard = SUBPROCESS_FD_LOCK.lock().expect("acquire test lock");

        // Background grandchild inherits stdout and holds it open for 30s unless
        // process-group termination kills the grandchild alongside the parent shell.
        let mut cmd = Command::new("sh");
        cmd.args(["-c", "sleep 30 & echo ready; wait"])
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .process_group(0);

        let mut child = cmd.spawn().expect("spawn shell process group");
        let stdout = child.stdout.take().expect("capture stdout");
        let mut reader = std::io::BufReader::new(stdout);
        let mut line = String::new();
        reader.read_line(&mut line).expect("read ready marker");
        assert_eq!(line.trim(), "ready");

        terminate_process_tree(&mut child);

        // If the grandchild `sleep 30` were leaked, this read would block for 30s;
        // once terminated, the kernel immediately closes its stdout fd -> EOF (0 bytes).
        let started = Instant::now();
        let mut buf = [0u8; 8];
        let bytes = reader.read(&mut buf).expect("read EOF after tree kill");
        assert_eq!(bytes, 0);
        assert!(
            started.elapsed() < Duration::from_secs(2),
            "Grandchild worker held stdout open after process-group stop"
        );
    }
}
