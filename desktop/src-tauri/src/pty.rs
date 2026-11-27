//! A child process on a pseudo-terminal.

// [INPUT] 无项目内依赖
// [OUTPUT]
// - Pty: 子进程及其读写与调整大小的句柄
// - open: 启动子进程
// - size: 终端尺寸
// [POS] 伪终端子进程。在伪终端里按给定环境、目录与尺寸启动子进程，交出读写两端与调整大小所需的句
//       柄。

use portable_pty::{native_pty_system, Child, CommandBuilder, MasterPty, PtySize};
use std::io::{Read, Write};
use std::path::Path;

pub struct Pty {
    pub pid: u32,
    pub child: Box<dyn Child + Send + Sync>,
    pub master: Box<dyn MasterPty + Send>,
    pub reader: Box<dyn Read + Send>,
    pub writer: Box<dyn Write + Send>,
}

pub fn size(cols: u16, rows: u16) -> PtySize {
    PtySize {
        rows: rows.max(2),
        cols: cols.max(10),
        pixel_width: 0,
        pixel_height: 0,
    }
}

/// Starts `program` as the session leader of a new terminal, with exactly `env` as its
/// environment and `cwd` as its working directory.
pub fn open(
    program: &Path,
    args: &[String],
    env: &std::collections::HashMap<String, String>,
    cwd: &Path,
    size: PtySize,
) -> Result<Pty, String> {
    let fail = |what: &str, error: &dyn std::fmt::Display| {
        eprintln!("terminal: {what}: {error}");
        "无法打开终端，请重新打开应用后再试".to_string()
    };
    let pair = native_pty_system()
        .openpty(size)
        .map_err(|e| fail("openpty", &e))?;
    let mut command = CommandBuilder::new(program);
    command.args(args);
    command.env_clear();
    for (key, value) in env {
        command.env(key, value);
    }
    command.cwd(cwd);
    let child = pair
        .slave
        .spawn_command(command)
        .map_err(|e| fail("spawn", &e))?;
    let pid = child
        .process_id()
        .ok_or_else(|| fail("spawn", &"no process id"))?;
    // The child holds the only slave end; keeping ours would stop the reader from seeing EOF.
    drop(pair.slave);
    let reader = pair
        .master
        .try_clone_reader()
        .map_err(|e| fail("reader", &e))?;
    let writer = pair.master.take_writer().map_err(|e| fail("writer", &e))?;
    Ok(Pty {
        pid,
        child,
        master: pair.master,
        reader,
        writer,
    })
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;
    use std::collections::HashMap;

    fn env() -> HashMap<String, String> {
        HashMap::from([
            ("TERM".to_string(), "xterm-256color".to_string()),
            ("PATH".to_string(), "/usr/bin:/bin".to_string()),
            ("MARKER".to_string(), "from-env".to_string()),
        ])
    }

    fn run(script: &str, cwd: &Path) -> (String, u32) {
        let args = ["-c".to_string(), script.to_string()];
        let mut pty = open(Path::new("/bin/sh"), &args, &env(), cwd, size(100, 30)).expect("opens");
        let mut output = Vec::new();
        let _ = pty.reader.read_to_end(&mut output);
        let code = pty.child.wait().expect("waits").exit_code();
        (String::from_utf8_lossy(&output).into_owned(), code)
    }

    #[test]
    fn runs_the_program_on_a_terminal_with_the_given_environment() {
        let (output, code) = run(
            "printf '%s|%s' \"$MARKER\" \"$(tty >/dev/null && echo tty)\"; exit 7",
            Path::new("/tmp"),
        );
        assert_eq!(output, "from-env|tty");
        assert_eq!(code, 7);
    }

    #[test]
    fn starts_in_the_requested_directory_and_size() {
        let (output, _) = run("pwd -P; stty size", Path::new("/tmp"));
        let lines: Vec<&str> = output.lines().map(str::trim).collect();
        assert_eq!(lines[0], "/private/tmp");
        assert_eq!(lines[1], "30 100");
    }

    #[test]
    fn input_reaches_the_program_and_resizing_is_applied() {
        let args = [
            "-c".to_string(),
            "read line; printf 'got:%s' \"$line\"; stty size".to_string(),
        ];
        let mut pty = open(
            Path::new("/bin/sh"),
            &args,
            &env(),
            Path::new("/tmp"),
            size(80, 24),
        )
        .expect("opens");
        pty.master.resize(size(120, 40)).expect("resizes");
        pty.writer.write_all(b"hello\n").expect("writes");
        let mut output = Vec::new();
        let _ = pty.reader.read_to_end(&mut output);
        let text = String::from_utf8_lossy(&output).replace('\r', "");
        assert!(text.contains("got:hello"), "{text:?}");
        assert!(text.contains("40 120"), "{text:?}");
    }
}
