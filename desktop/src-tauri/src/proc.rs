//! Running a child process to completion with a deadline.

// [INPUT]
// - platform::hide_console_window (POS: 跨平台原生原语层)
// [OUTPUT]
// - run: 运行并等待
// - Output: 退出状态与两路输出
// [POS] 带期限的子进程。运行子进程直到结束或超时（超时即杀掉），收集标准输出与错误输出，
//       不等待仍握着管道的后台进程。

use crate::platform;
use std::io::{self, Read};
use std::process::{Command, ExitStatus, Stdio};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

const POLL: Duration = Duration::from_millis(15);
/// How long output still in flight may take to arrive once the process itself is gone.
const DRAIN_GRACE: Duration = Duration::from_millis(300);

pub struct Output {
    pub status: ExitStatus,
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
}

type Shared = Arc<Mutex<Vec<u8>>>;

fn lock(buffer: &Shared) -> MutexGuard<'_, Vec<u8>> {
    buffer
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
}

fn collect<R: Read + Send + 'static>(mut pipe: R) -> (Shared, JoinHandle<()>) {
    let buffer = Shared::default();
    let sink = Arc::clone(&buffer);
    let reader = thread::spawn(move || {
        let mut chunk = [0u8; 8192];
        while let Ok(read) = pipe.read(&mut chunk) {
            if read == 0 {
                break;
            }
            lock(&sink).extend_from_slice(&chunk[..read]);
        }
    });
    (buffer, reader)
}

/// Runs `command` with stdin closed and returns what it printed. A process that outlives
/// `timeout` is killed and reported as `TimedOut`.
///
/// Output is gathered on the side and not waited for indefinitely: a login shell may leave
/// background processes holding its pipes open long after it has exited.
pub fn run(command: &mut Command, timeout: Duration) -> io::Result<Output> {
    platform::hide_console_window(command);
    let mut child = command
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()?;
    let (stdout, stdout_reader) = collect(child.stdout.take().expect("stdout is piped"));
    let (stderr, stderr_reader) = collect(child.stderr.take().expect("stderr is piped"));

    let deadline = Instant::now() + timeout;
    let status = loop {
        if let Some(status) = child.try_wait()? {
            break status;
        }
        if Instant::now() >= deadline {
            let _ = child.kill();
            let _ = child.wait();
            return Err(io::Error::new(io::ErrorKind::TimedOut, "command timed out"));
        }
        thread::sleep(POLL);
    };

    let drained = Instant::now() + DRAIN_GRACE;
    while !(stdout_reader.is_finished() && stderr_reader.is_finished()) && Instant::now() < drained
    {
        thread::sleep(POLL);
    }
    let stdout = lock(&stdout).clone();
    let stderr = lock(&stderr).clone();
    Ok(Output {
        status,
        stdout,
        stderr,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn shell(script: &str) -> Command {
        #[cfg(windows)]
        {
            let mut command = Command::new("cmd.exe");
            command.args(["/d", "/c", script]);
            command
        }
        #[cfg(not(windows))]
        {
            let mut command = Command::new("/bin/sh");
            command.args(["-c", script]);
            command
        }
    }

    #[test]
    fn captures_output_and_status() {
        #[cfg(windows)]
        let script = "echo out& echo err 1>&2& exit /b 3";
        #[cfg(not(windows))]
        let script = "printf out; printf err >&2; exit 3";
        let output = run(&mut shell(script), Duration::from_secs(5)).expect("runs");
        assert_eq!(output.status.code(), Some(3));
        assert!(String::from_utf8_lossy(&output.stdout).trim() == "out");
        assert!(String::from_utf8_lossy(&output.stderr).trim() == "err");
    }

    #[test]
    fn kills_a_process_that_overstays() {
        let started = Instant::now();
        #[cfg(windows)]
        let script = "ping -n 30 127.0.0.1 >nul";
        #[cfg(not(windows))]
        let script = "sleep 30";
        let error = run(&mut shell(script), Duration::from_millis(200))
            .err()
            .expect("fails");
        assert_eq!(error.kind(), io::ErrorKind::TimedOut);
        assert!(started.elapsed() < Duration::from_secs(5));
    }

    #[cfg(unix)]
    #[test]
    fn does_not_wait_for_background_processes_holding_the_pipe() {
        let started = Instant::now();
        let output = run(
            &mut shell("printf done; sleep 20 &"),
            Duration::from_secs(5),
        )
        .expect("runs");
        assert_eq!(output.stdout, b"done");
        assert!(started.elapsed() < Duration::from_secs(5));
    }

    #[test]
    fn reports_a_missing_program() {
        let error = run(
            &mut Command::new("/nonexistent/agy-core"),
            Duration::from_secs(1),
        )
        .err()
        .expect("fails");
        assert_eq!(error.kind(), io::ErrorKind::NotFound);
    }
}
