//! ACP session manager: one supervised `agy-core acp-session` child per workspace tab.
//!
//! Sends JSON control commands over child `stdin`, streams normalized NDJSON events from `stdout`
//! over a Tauri `Channel<Value>`, and ensures graceful process-tree cleanup on close or app exit.

// [INPUT]
// - core::command_with_env (POS: Python 核心调用)
// - platform::{hide_console_window, signal_session} (POS: 跨平台子进程终止)
// - proxy::env_with_proxy (POS: 网络代理环境)
// - shell_env::get (POS: 登录 shell 环境)
// [OUTPUT]
// - NewSession / Sessions / read_image_data_uri: ACP 会话创建、指令发送、关闭、全局关闭与图片预览编码
// [POS] ACP 会话管理器。替代旧 PTY 终端与状态轮询，通过管道直驱 `agy-core acp-session`。

use crate::{core, platform, proxy, shell_env};
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::fs;
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread;
use std::time::{Duration, Instant};
use tauri::ipc::Channel;
use tauri::{AppHandle, Manager};

const STOP_GRACE: Duration = Duration::from_secs(5);
const DRAIN_DELAY: Duration = Duration::from_millis(50);
const MAX_IMAGE_BYTES: u64 = 10 * 1024 * 1024;
const B64_ALPHABET: &[u8; 64] =
    b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct NewSession {
    pub account: String,
    pub model: Option<String>,
    pub mode: Option<String>,
    pub thought_level: Option<String>,
    pub cwd: PathBuf,
    pub resume_id: Option<String>,
    pub load_id: Option<String>,
    pub proxy_url: Option<String>,
}

impl NewSession {
    fn validate(&self) -> Result<(), String> {
        if !self.cwd.is_dir() {
            return Err(format!("找不到工作目录：{}", self.cwd.display()));
        }
        Ok(())
    }

    fn acp_args(&self) -> Vec<String> {
        let mut args = vec![
            "acp-session".to_string(),
            "--account".to_string(),
            self.account.clone(),
            "--cwd".to_string(),
            self.cwd.to_string_lossy().into_owned(),
        ];
        if let Some(model) = self.model.as_deref().filter(|s| !s.is_empty()) {
            args.push("--model".to_string());
            args.push(model.to_string());
        }
        if let Some(mode) = self.mode.as_deref().filter(|s| !s.is_empty()) {
            args.push("--mode".to_string());
            args.push(mode.to_string());
        }
        if let Some(thought) = self.thought_level.as_deref().filter(|s| !s.is_empty()) {
            args.push("--thought-level".to_string());
            args.push(thought.to_string());
        }
        if let Some(load) = self.load_id.as_deref().filter(|s| !s.is_empty()) {
            args.push("--load".to_string());
            args.push(load.to_string());
        } else if let Some(resume) = self.resume_id.as_deref().filter(|s| !s.is_empty()) {
            args.push("--resume".to_string());
            args.push(resume.to_string());
        }
        args
    }
}

struct Session {
    pid: u32,
    stdin: Mutex<Option<ChildStdin>>,
    reaped: AtomicBool,
}

#[derive(Default)]
pub struct Sessions {
    live: Mutex<HashMap<String, Arc<Session>>>,
    next_id: Mutex<u64>,
}

fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
}

impl Sessions {
    fn new_id(&self) -> String {
        let mut seq = lock(&self.next_id);
        *seq += 1;
        format!("acp-{}", *seq)
    }

    fn get(&self, id: &str) -> Option<Arc<Session>> {
        lock(&self.live).get(id).cloned()
    }

    pub fn running(&self) -> usize {
        lock(&self.live).len()
    }

    pub fn create(
        &self,
        app: &AppHandle,
        request: &NewSession,
        on_event: Channel<Value>,
    ) -> Result<String, String> {
        request.validate()?;
        let id = self.new_id();
        let args = request.acp_args();
        let arg_refs: Vec<&str> = args.iter().map(String::as_str).collect();
        let proxy_url = request.proxy_url.as_deref().unwrap_or("");
        let env = proxy::env_with_proxy(shell_env::get(), proxy_url)?;
        let mut command = core::command_with_env(&arg_refs, &env)?;
        command
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());

        let mut child = command.spawn().map_err(|error| {
            eprintln!("agy-core acp-session spawn failed: {error}");
            "没能启动会话进程，请稍后重试".to_string()
        })?;
        let pid = child.id();
        let stdin = child.stdin.take();
        let stdout = child.stdout.take();
        let stderr = child.stderr.take();

        let session = Arc::new(Session {
            pid,
            stdin: Mutex::new(stdin),
            reaped: AtomicBool::new(false),
        });
        lock(&self.live).insert(id.clone(), Arc::clone(&session));

        if let Some(err_stream) = stderr {
            drain_stderr(err_stream);
        }
        let stdout_handle = stdout.map(|out| forward_stdout(out, on_event.clone()));
        await_exit(app.clone(), id.clone(), child, session, on_event, stdout_handle);
        Ok(id)
    }

    pub fn send(&self, id: &str, command: &Value) -> Result<(), String> {
        let Some(session) = self.get(id) else {
            return Err("会话已结束".to_string());
        };
        let encoded = format!("{command}\n");
        let mut guard = lock(&session.stdin);
        let Some(stdin) = guard.as_mut() else {
            return Err("会话通道已关闭".to_string());
        };
        if let Err(err) = stdin
            .write_all(encoded.as_bytes())
            .and_then(|()| stdin.flush())
        {
            *guard = None;
            return Err(format!("发送指令失败：{err}"));
        }
        Ok(())
    }

    pub fn close(&self, id: &str) {
        if let Some(session) = self.get(id) {
            stop(&session);
        }
    }

    pub fn shutdown(&self) {
        let sessions: Vec<Arc<Session>> = lock(&self.live).values().cloned().collect();
        sessions.iter().for_each(stop);
        let deadline = Instant::now() + STOP_GRACE + DRAIN_DELAY * 2;
        while self.running() > 0 && Instant::now() < deadline {
            thread::sleep(Duration::from_millis(25));
        }
    }
}

fn drain_stderr(mut stream: impl Read + Send + 'static) {
    thread::spawn(move || {
        let mut buf = [0u8; 4096];
        while let Ok(read) = stream.read(&mut buf) {
            if read == 0 {
                break;
            }
        }
    });
}

fn forward_stdout(
    stdout: impl Read + Send + 'static,
    on_event: Channel<Value>,
) -> thread::JoinHandle<()> {
    thread::spawn(move || {
        let reader = BufReader::new(stdout);
        for line in reader.lines() {
            let Ok(text) = line else {
                break;
            };
            let trimmed = text.trim();
            if trimmed.is_empty() {
                continue;
            }
            if let Ok(value) = serde_json::from_str::<Value>(trimmed) {
                let _ = on_event.send(value);
            }
        }
    })
}

fn await_exit(
    app: AppHandle,
    id: String,
    mut child: Child,
    session: Arc<Session>,
    on_event: Channel<Value>,
    stdout_handle: Option<thread::JoinHandle<()>>,
) {
    thread::spawn(move || {
        let code = child.wait().ok().and_then(|status| status.code());
        session.reaped.store(true, Ordering::Release);
        *lock(&session.stdin) = None;
        if let Some(handle) = stdout_handle {
            let _ = handle.join();
        }
        lock(&app.state::<Sessions>().live).remove(&id);
        let _ = on_event.send(json!({ "event": "exit", "code": code }));
    });
}

fn stop(session: &Arc<Session>) {
    {
        let mut guard = lock(&session.stdin);
        if let Some(mut stdin) = guard.take() {
            let _ = stdin.write_all(b"{\"cmd\":\"shutdown\"}\n");
            let _ = stdin.flush();
        }
    }
    let session = Arc::clone(session);
    thread::spawn(move || {
        let deadline = Instant::now() + STOP_GRACE;
        while !session.reaped.load(Ordering::Acquire) && Instant::now() < deadline {
            thread::sleep(Duration::from_millis(50));
        }
        if !session.reaped.load(Ordering::Acquire) {
            platform::signal_session(session.pid, true, false);
            let kill_deadline = Instant::now() + Duration::from_secs(1);
            while !session.reaped.load(Ordering::Acquire) && Instant::now() < kill_deadline {
                thread::sleep(Duration::from_millis(40));
            }
            if !session.reaped.load(Ordering::Acquire) {
                platform::signal_session(session.pid, true, true);
            }
        }
    });
}

pub fn read_image_data_uri(path: &Path) -> Result<String, String> {
    let ext = path
        .extension()
        .and_then(|s| s.to_str())
        .map(str::to_ascii_lowercase)
        .unwrap_or_default();
    let mime = match ext.as_str() {
        "png" => "image/png",
        "jpg" | "jpeg" => "image/jpeg",
        "webp" => "image/webp",
        "gif" => "image/gif",
        _ => return Err("仅支持 PNG、JPEG、WebP 或 GIF 图片".to_string()),
    };
    let meta = fs::metadata(path).map_err(|_| "无法读取图片文件".to_string())?;
    if !meta.is_file() || meta.len() > MAX_IMAGE_BYTES {
        return Err("图片大小不能超过 10 MB".to_string());
    }
    let bytes = fs::read(path).map_err(|_| "读取图片内容失败".to_string())?;
    Ok(format!("data:{mime};base64,{}", encode_base64(&bytes)))
}

fn encode_base64(input: &[u8]) -> String {
    let mut out = String::with_capacity(input.len().div_ceil(3) * 4);
    for chunk in input.chunks(3) {
        let b0 = usize::from(chunk[0]);
        let b1 = usize::from(chunk.get(1).copied().unwrap_or(0));
        let b2 = usize::from(chunk.get(2).copied().unwrap_or(0));
        let n = (b0 << 16) | (b1 << 8) | b2;
        out.push(char::from(B64_ALPHABET[(n >> 18) & 0x3F]));
        out.push(char::from(B64_ALPHABET[(n >> 12) & 0x3F]));
        out.push(if chunk.len() > 1 {
            char::from(B64_ALPHABET[(n >> 6) & 0x3F])
        } else {
            '='
        });
        out.push(if chunk.len() > 2 {
            char::from(B64_ALPHABET[n & 0x3F])
        } else {
            '='
        });
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn builds_acp_args_for_new_load_and_resume() {
        let cwd = std::env::temp_dir();
        let req = NewSession {
            account: "auto".to_string(),
            model: Some("gemini-4-neon-high".to_string()),
            mode: Some("accept-edits".to_string()),
            thought_level: Some("high".to_string()),
            cwd: cwd.clone(),
            resume_id: Some("r1".to_string()),
            load_id: Some("l1".to_string()),
            proxy_url: None,
        };
        assert_eq!(
            req.acp_args(),
            vec![
                "acp-session",
                "--account",
                "auto",
                "--cwd",
                cwd.to_string_lossy().as_ref(),
                "--model",
                "gemini-4-neon-high",
                "--mode",
                "accept-edits",
                "--thought-level",
                "high",
                "--load",
                "l1",
            ]
        );
    }

    #[test]
    fn encodes_base64_and_rejects_missing_cwd() {
        assert_eq!(encode_base64(b"hi!"), "aGkh");
        assert_eq!(encode_base64(b"a"), "YQ==");
        let missing = NewSession {
            account: "auto".to_string(),
            model: None,
            mode: None,
            thought_level: None,
            cwd: std::env::temp_dir().join("agy-definitely-missing-folder"),
            resume_id: None,
            load_id: None,
            proxy_url: None,
        };
        assert!(missing.validate().is_err());
    }
}
