//! Terminal sessions: one pseudo-terminal each, running `agy-core launch`.
//!
//! Terminal bytes travel to the window over a raw channel; status changes and the end of a
//! session are events. The core process is the session leader, so ending a session means
//! asking it to stop (it stops agy) and, failing that, killing its process group.

// [INPUT]
// - core::invocation_with_env (POS: Python 核心调用)
// - platform::signal_session (POS: 跨平台原生原语层)
// - proxy::env_with_proxy (POS: 网络代理支持)
// - pty::open, Pty, size (POS: 伪终端子进程)
// - shell_env::get, home (POS: 登录 shell 环境)
// - status::path_for, Watch (POS: 会话状态文件)
// [OUTPUT]
// - Sessions: 创建、写入、调整大小、关闭会话，统计运行中的会话，退出时收尾
// - NewSession: 新会话的参数（账号、模型、目录、续接对话、代理、终端尺寸）
// [POS] 终端会话管理。每个会话一个伪终端，注入可选代理环境后运行 agy-core launch；终端字节经原始通道
//       送到窗口，状态变化与会话结束以事件通知；结束会话先请核心停止 agy，不行再杀进程组。

use crate::pty::{self, Pty};
use crate::{core, platform, proxy, shell_env, status};
use portable_pty::MasterPty;
use serde::Deserialize;
use serde_json::json;
use std::collections::HashMap;
use std::io::{Read, Write};
use std::path::Path;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::mpsc::{self, Sender};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tauri::ipc::{Channel, InvokeResponseBody};
use tauri::{AppHandle, Emitter, Manager};

const STATUS_POLL: Duration = Duration::from_millis(250);
/// Output still buffered when the process exits is given this long to reach the window.
const DRAIN: Duration = Duration::from_millis(150);
const STOP_GRACE: Duration = Duration::from_secs(5);
const READ_CHUNK: usize = 16 * 1024;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct NewSession {
    /// An account's e-mail, or `auto:<group>` to rotate within a rotation group.
    pub account: String,
    /// A model id; empty for agy's default.
    pub model: String,
    pub cwd: String,
    /// The conversation to reopen; empty for a new one.
    pub resume: String,
    /// Optional proxy URL for this session; empty to follow the inherited environment.
    #[serde(default)]
    pub proxy: String,
    pub cols: u16,
    pub rows: u16,
}

impl NewSession {
    /// `--name=value` keeps values that start with a dash from being read as options.
    fn launch_args(&self, status_file: &Path) -> Vec<String> {
        vec![
            "launch".to_string(),
            format!("--account={}", self.account),
            format!("--status-file={}", status_file.display()),
            format!("--model={}", self.model),
            format!("--cwd={}", self.cwd),
            format!("--resume={}", self.resume),
        ]
    }
}

struct Session {
    pid: u32,
    master: Mutex<Box<dyn MasterPty + Send>>,
    /// Keystrokes in order; a thread of its own feeds them to the terminal, so a full
    /// terminal buffer (a large paste) never blocks the caller.
    input: Sender<Vec<u8>>,
    /// The process has been reaped: its pid must not be signalled any more.
    reaped: AtomicBool,
    /// No more output is forwarded.
    closed: AtomicBool,
}

#[derive(Default)]
pub struct Sessions {
    live: Mutex<HashMap<String, Arc<Session>>>,
    counter: AtomicU64,
}

fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
}

fn unix_millis() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |elapsed| elapsed.as_millis())
}

impl Sessions {
    pub fn running(&self) -> usize {
        lock(&self.live).len()
    }

    fn get(&self, id: &str) -> Option<Arc<Session>> {
        lock(&self.live).get(id).cloned()
    }

    pub fn create(
        &self,
        app: &AppHandle,
        request: &NewSession,
        on_data: Channel<InvokeResponseBody>,
    ) -> Result<String, String> {
        let id = format!(
            "{:x}-{}",
            unix_millis(),
            self.counter.fetch_add(1, Ordering::Relaxed)
        );
        let home = shell_env::home();
        let env = proxy::env_with_proxy(shell_env::get(), &request.proxy)?;
        let status_file = status::path_for(&env, &id);
        let launch_args = request.launch_args(&status_file);
        let arg_refs: Vec<&str> = launch_args.iter().map(String::as_str).collect();
        let (program, args) = core::invocation_with_env(&arg_refs, &env)?;
        let Pty {
            pid,
            child,
            master,
            reader,
            writer,
        } = pty::open(
            &program,
            &args,
            &env,
            Path::new(&home),
            pty::size(request.cols, request.rows),
        )?;
        let (input, typed) = mpsc::channel();
        feed_input(writer, typed);
        let session = Arc::new(Session {
            pid,
            master: Mutex::new(master),
            input,
            reaped: AtomicBool::new(false),
            closed: AtomicBool::new(false),
        });
        lock(&self.live).insert(id.clone(), Arc::clone(&session));

        forward_output(reader, on_data, Arc::clone(&session));
        let poller = poll_status(
            app.clone(),
            id.clone(),
            status::Watch::new(status_file),
            &session,
        );
        await_exit(app.clone(), id.clone(), child, session, poller);
        Ok(id)
    }

    pub fn write(&self, id: &str, data: &str) {
        if let Some(session) = self.get(id) {
            let _ = session.input.send(data.as_bytes().to_vec());
        }
    }

    pub fn resize(&self, id: &str, cols: u16, rows: u16) {
        if let Some(session) = self.get(id) {
            let _ = lock(&session.master).resize(pty::size(cols, rows));
        }
    }

    /// Ends one session: asked to stop first, killed if it does not.
    pub fn close(&self, id: &str) {
        if let Some(session) = self.get(id) {
            stop(&session);
        }
    }

    /// Ends every session and waits briefly for the processes to be gone.
    pub fn shutdown(&self) {
        let sessions: Vec<Arc<Session>> = lock(&self.live).values().cloned().collect();
        sessions.iter().for_each(stop);
        let deadline = Instant::now() + STOP_GRACE + DRAIN * 2;
        while self.running() > 0 && Instant::now() < deadline {
            thread::sleep(Duration::from_millis(25));
        }
    }
}

fn emit_status(app: &AppHandle, id: &str, status: serde_json::Value) {
    let _ = app.emit("session-status", json!({ "id": id, "status": status }));
}

/// Emits every change of the session's status file until the session is closed.
fn poll_status(
    app: AppHandle,
    id: String,
    mut watching: status::Watch,
    session: &Arc<Session>,
) -> thread::JoinHandle<status::Watch> {
    let session = Arc::clone(session);
    thread::spawn(move || {
        while !session.closed.load(Ordering::Acquire) {
            if let Some(status) = watching.changed() {
                emit_status(&app, &id, status);
            }
            thread::sleep(STATUS_POLL);
        }
        watching
    })
}

/// Waits for the process, then reports the last status and the end of the session.
fn await_exit(
    app: AppHandle,
    id: String,
    mut child: Box<dyn portable_pty::Child + Send + Sync>,
    session: Arc<Session>,
    poller: thread::JoinHandle<status::Watch>,
) {
    thread::spawn(move || {
        let code = child.wait().map(|status| status.exit_code()).ok();
        session.reaped.store(true, Ordering::Release);
        lock(&app.state::<Sessions>().live).remove(&id);
        thread::sleep(DRAIN);
        session.closed.store(true, Ordering::Release);
        // A failure's reason is written just before the process exits.
        if let Ok(mut watching) = poller.join() {
            if let Some(status) = watching.changed() {
                emit_status(&app, &id, status);
            }
            watching.remove();
        }
        let _ = app.emit("session-exit", json!({ "id": id, "code": code }));
    });
}

fn feed_input(mut writer: Box<dyn Write + Send>, typed: mpsc::Receiver<Vec<u8>>) {
    thread::spawn(move || {
        for bytes in typed {
            if writer
                .write_all(&bytes)
                .and_then(|()| writer.flush())
                .is_err()
            {
                break;
            }
        }
    });
}

fn forward_output(
    mut reader: Box<dyn Read + Send>,
    on_data: Channel<InvokeResponseBody>,
    session: Arc<Session>,
) {
    thread::spawn(move || {
        let mut chunk = vec![0u8; READ_CHUNK];
        loop {
            match reader.read(&mut chunk) {
                Ok(0) | Err(_) => break,
                Ok(read) => {
                    if session.closed.load(Ordering::Acquire) {
                        break;
                    }
                    let body = InvokeResponseBody::Raw(chunk[..read].to_vec());
                    if on_data.send(body).is_err() {
                        break;
                    }
                }
            }
        }
    });
}

fn stop(session: &Arc<Session>) {
    if !session.reaped.load(Ordering::Acquire) {
        platform::signal_session(session.pid, false, false);
    }
    let session = Arc::clone(session);
    thread::spawn(move || {
        let deadline = Instant::now() + STOP_GRACE;
        while !session.reaped.load(Ordering::Acquire) && Instant::now() < deadline {
            thread::sleep(Duration::from_millis(50));
        }
        if !session.reaped.load(Ordering::Acquire) {
            platform::signal_session(session.pid, true, true);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    fn request(account: &str, model: &str, resume: &str) -> NewSession {
        NewSession {
            account: account.into(),
            model: model.into(),
            cwd: "/work/-odd dir".into(),
            resume: resume.into(),
            proxy: String::new(),
            cols: 100,
            rows: 30,
        }
    }

    #[test]
    fn launch_arguments_survive_odd_values() {
        let args = request("a@x.com", "", "").launch_args(Path::new("/tmp/s.json"));
        assert_eq!(
            args,
            [
                "launch",
                "--account=a@x.com",
                "--status-file=/tmp/s.json",
                "--model=",
                "--cwd=/work/-odd dir",
                "--resume=",
            ]
        );
    }

    #[test]
    fn a_conversation_to_resume_is_passed_along() {
        let args = request("auto:Pro", "claude-sonnet-4-6", "abc-123").launch_args(Path::new("/s"));
        assert!(args.contains(&"--resume=abc-123".to_string()));
        assert!(args.contains(&"--model=claude-sonnet-4-6".to_string()));
    }

    #[test]
    fn a_rotation_group_travels_inside_the_account_argument() {
        let args = request("auto:-个人 组", "", "").launch_args(Path::new("/s"));
        assert_eq!(args[1], "--account=auto:-个人 组");
    }

    #[test]
    fn requests_use_camel_case_from_the_window() {
        let parsed: NewSession = serde_json::from_value(json!({
            "account": "auto:Pro", "model": "", "cwd": "/w", "resume": "", "cols": 80, "rows": 24
        }))
        .expect("parses");
        assert_eq!(
            (
                parsed.account.as_str(),
                parsed.proxy.as_str(),
                parsed.cols,
                parsed.rows
            ),
            ("auto:Pro", "", 80, 24)
        );

        let with_proxy: NewSession = serde_json::from_value(json!({
            "account": "auto:Pro",
            "model": "",
            "cwd": "/w",
            "resume": "",
            "proxy": "socks5://127.0.0.1:7890",
            "cols": 80,
            "rows": 24
        }))
        .expect("parses with proxy");
        assert_eq!(with_proxy.proxy, "socks5://127.0.0.1:7890");
    }
}
