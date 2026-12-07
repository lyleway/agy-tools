//! Core commands that report while they run (refreshing quota, adding an account, looking after
//! the Antigravity app's account).
//!
//! Each prints one JSON object per line; every line is forwarded to the window as an event.
//! After the process has ended the window gets one last `{"event": "exit", "code": ...}`.

// [INPUT]
// - core::command_with_env (POS: Python 核心调用)
// - platform::terminate_pid (POS: 跨平台原生原语层)
// - proxy::env_with_proxy (POS: 网络代理支持)
// - shell_env::get (POS: 登录 shell 环境)
// [OUTPUT]
// - Streams: 启动、停止、向进程发送输入、退出时收尾
// - Kind / Started: 任务种类与启动结果
// [POS] 流式核心命令。按可选默认代理环境运行边执行边逐行汇报的核心命令（刷新额度、添加账号、
//       看管 Antigravity 应用的账号），每行 JSON 转发给窗口，进程结束后再发一条 exit 事件；
//       添加账号还能接收窗口的输入，看管应用的任务可由窗口随时停止。

use crate::{core, platform, proxy, shell_env};
use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, ChildStdout, Stdio};
use std::sync::{Mutex, MutexGuard};
use std::thread;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter, Manager};

const SHUTDOWN_GRACE: Duration = Duration::from_secs(5);

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Kind {
    Refresh,
    AddAccount,
    AppAuto,
}

const KINDS: [Kind; 3] = [Kind::Refresh, Kind::AddAccount, Kind::AppAuto];

impl Kind {
    fn event(self) -> &'static str {
        match self {
            Kind::Refresh => "refresh",
            Kind::AddAccount => "add-account",
            Kind::AppAuto => "app-auto",
        }
    }

    /// Whether the window sends commands to the process.
    fn interactive(self) -> bool {
        self == Kind::AddAccount
    }
}

#[derive(Debug, PartialEq, Eq)]
pub enum Started {
    Launched,
    AlreadyRunning,
}

struct Running {
    pid: u32,
    stdin: Option<std::process::ChildStdin>,
}

type Slot = Mutex<Option<Running>>;

/// At most one process per kind at a time.
#[derive(Default)]
pub struct Streams {
    refresh: Slot,
    add_account: Slot,
    app_auto: Slot,
}

fn lock(slot: &Slot) -> MutexGuard<'_, Option<Running>> {
    slot.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
}

impl Streams {
    fn slot(&self, kind: Kind) -> &Slot {
        match kind {
            Kind::Refresh => &self.refresh,
            Kind::AddAccount => &self.add_account,
            Kind::AppAuto => &self.app_auto,
        }
    }

    pub fn start(
        &self,
        app: &AppHandle,
        kind: Kind,
        args: &[&str],
        proxy_url: &str,
    ) -> Result<Started, String> {
        let mut slot = lock(self.slot(kind));
        if slot.is_some() {
            return Ok(Started::AlreadyRunning);
        }
        let env = proxy::env_with_proxy(shell_env::get(), proxy_url)?;
        let mut command = core::command_with_env(args, &env)?;
        command
            .stdin(if kind.interactive() {
                Stdio::piped()
            } else {
                Stdio::null()
            })
            .stdout(Stdio::piped())
            .stderr(Stdio::inherit());
        let mut child = command.spawn().map_err(|error| {
            eprintln!("agy-core {args:?}: {error}");
            "无法启动 Agy 核心组件，请重新打开应用后再试".to_string()
        })?;
        let stdout = child.stdout.take().expect("stdout is piped");
        *slot = Some(Running {
            pid: child.id(),
            stdin: child.stdin.take(),
        });
        drop(slot);

        let app = app.clone();
        thread::spawn(move || {
            let emit_app = app.clone();
            relay(
                child,
                stdout,
                move |event| {
                    let _ = emit_app.emit(kind.event(), event);
                },
                || *lock(app.state::<Streams>().slot(kind)) = None,
            );
        });
        Ok(Started::Launched)
    }

    /// Sends one command line to the running process; false when there is none to receive it.
    pub fn send(&self, kind: Kind, message: &Value) -> bool {
        let mut slot = lock(self.slot(kind));
        let Some(stdin) = slot.as_mut().and_then(|running| running.stdin.as_mut()) else {
            return false;
        };
        writeln!(stdin, "{message}")
            .and_then(|()| stdin.flush())
            .is_ok()
    }

    /// Asks the process of `kind` to end: its slot is freed and the window hears `exit` once it
    /// has. Nothing happens when none is running.
    pub fn stop(&self, kind: Kind) {
        if let Some(running) = lock(self.slot(kind)).as_ref() {
            platform::terminate_pid(running.pid);
        }
    }

    fn is_running(&self) -> bool {
        KINDS
            .into_iter()
            .any(|kind| lock(self.slot(kind)).is_some())
    }

    /// Asks the processes to stop (an account being added then puts the previous login back)
    /// and waits briefly for them to be gone.
    pub fn shutdown(&self) {
        let _ = self.send(Kind::AddAccount, &json!({"cmd": "cancel"}));
        let deadline = Instant::now() + Duration::from_secs(1);
        while lock(&self.add_account).is_some() && Instant::now() < deadline {
            thread::sleep(Duration::from_millis(25));
        }
        for kind in KINDS {
            self.stop(kind);
        }
        let deadline = Instant::now() + SHUTDOWN_GRACE;
        while self.is_running() && Instant::now() < deadline {
            thread::sleep(Duration::from_millis(25));
        }
    }
}

/// Forwards the JSON lines, then reports the end. `finished` runs before the final event so
/// that a listener may start the next process as soon as it hears about the exit.
fn relay(
    mut child: Child,
    stdout: ChildStdout,
    mut emit: impl FnMut(Value),
    finished: impl FnOnce(),
) {
    for line in BufReader::new(stdout).lines().map_while(Result::ok) {
        if let Ok(event) = serde_json::from_str::<Value>(&line) {
            emit(event);
        }
    }
    let code = child.wait().ok().and_then(|status| status.code());
    finished();
    emit(json!({ "event": "exit", "code": code }));
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;
    use std::process::Command;

    fn spawn(script: &str) -> (Child, ChildStdout) {
        #[cfg(windows)]
        let mut command = {
            use std::os::windows::process::CommandExt;
            let mut c = Command::new("cmd.exe");
            // cmd.exe does not read quotes the way std escapes them, so the script goes in as is.
            c.args(["/d", "/c"]).raw_arg(script);
            c
        };
        #[cfg(not(windows))]
        let mut command = {
            let mut c = Command::new("/bin/sh");
            c.args(["-c", script]);
            c
        };
        let mut child = command.stdout(Stdio::piped()).spawn().expect("spawns");
        let stdout = child.stdout.take().expect("piped");
        (child, stdout)
    }

    #[test]
    fn forwards_json_lines_then_reports_the_exit() {
        #[cfg(windows)]
        let script = r#"echo {"event":"a"}& echo noise& echo {"event":"b"}& exit /b 4"#;
        #[cfg(not(windows))]
        let script = r#"echo '{"event":"a"}'; echo noise; echo '{"event":"b"}'; exit 4"#;
        let (child, stdout) = spawn(script);
        let log = RefCell::new(Vec::<String>::new());
        relay(
            child,
            stdout,
            |event| log.borrow_mut().push(event.to_string()),
            || log.borrow_mut().push("slot cleared".into()),
        );
        assert_eq!(
            log.into_inner(),
            vec![
                r#"{"event":"a"}"#,
                r#"{"event":"b"}"#,
                "slot cleared",
                r#"{"code":4,"event":"exit"}"#,
            ]
        );
    }

    #[cfg(unix)]
    #[test]
    fn a_process_killed_by_a_signal_has_no_exit_code() {
        let (child, stdout) = spawn("kill -9 $$");
        let events = RefCell::new(Vec::<Value>::new());
        relay(
            child,
            stdout,
            |event| events.borrow_mut().push(event),
            || {},
        );
        assert_eq!(
            events.into_inner(),
            vec![json!({"event": "exit", "code": null})]
        );
    }

    #[test]
    fn every_kind_has_its_own_event_and_its_own_slot() {
        let events: Vec<&str> = KINDS.into_iter().map(Kind::event).collect();
        assert_eq!(events, ["refresh", "add-account", "app-auto"]);
        let streams = Streams::default();
        let slots: Vec<*const Slot> = KINDS
            .into_iter()
            .map(|kind| streams.slot(kind) as *const Slot)
            .collect();
        for (index, slot) in slots.iter().enumerate() {
            assert!(!slots[index + 1..].contains(slot));
        }
    }

    #[test]
    fn only_adding_an_account_takes_input() {
        let interactive: Vec<Kind> = KINDS
            .into_iter()
            .filter(|kind| kind.interactive())
            .collect();
        assert_eq!(interactive, [Kind::AddAccount]);
    }

    #[test]
    fn stopping_without_a_running_process_is_nothing() {
        let streams = Streams::default();
        streams.stop(Kind::AppAuto);
        assert!(!streams.is_running());
    }

    #[cfg(unix)]
    #[test]
    fn stopping_ends_that_process_and_only_that_one() {
        let streams = Streams::default();
        let spawn_sleeper = || {
            Command::new("/bin/sleep")
                .arg("30")
                .stdout(Stdio::piped())
                .spawn()
                .expect("spawns")
        };
        let mut watched = spawn_sleeper();
        let mut refreshing = spawn_sleeper();
        *lock(&streams.app_auto) = Some(Running {
            pid: watched.id(),
            stdin: None,
        });
        *lock(&streams.refresh) = Some(Running {
            pid: refreshing.id(),
            stdin: None,
        });

        streams.stop(Kind::AppAuto);

        // Ended by the signal: no exit code. The other one is still there to be ended by hand.
        assert_eq!(watched.wait().expect("waits").code(), None);
        assert!(refreshing.try_wait().expect("polls").is_none());
        refreshing.kill().expect("kills");
        refreshing.wait().expect("waits");
    }

    #[test]
    fn sending_without_a_running_process_reports_failure() {
        assert!(!Streams::default().send(Kind::AddAccount, &json!({"cmd": "cancel"})));
    }

    #[cfg(unix)]
    #[test]
    fn commands_reach_the_process_standard_input() {
        let streams = Streams::default();
        let mut child = Command::new("/bin/cat")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .expect("spawns");
        let stdout = child.stdout.take().expect("piped");
        *lock(&streams.add_account) = Some(Running {
            pid: child.id(),
            stdin: child.stdin.take(),
        });

        assert!(streams.send(Kind::AddAccount, &json!({"cmd": "code", "value": "4/0A"})));
        // Closing the pipe lets `cat` finish; its echo is the line that was sent.
        lock(&streams.add_account).take();
        let events = RefCell::new(Vec::<Value>::new());
        relay(
            child,
            stdout,
            |event| events.borrow_mut().push(event),
            || {},
        );
        assert_eq!(events.borrow()[0], json!({"cmd": "code", "value": "4/0A"}));
    }
}
