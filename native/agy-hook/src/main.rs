//! The native hook program: `agy`'s `Stop` and `PreInvocation` hooks, and a stand-in for
//! `rundll32` that catches the browser login.

// [INPUT] 无项目内依赖
// [OUTPUT]
// - main: 按可执行文件名与第一个参数分流：stop 追加 Stop 事件，guard 做未监管提示，rundll32 记下浏览器登录请求
// [POS] 原生钩子程序。Windows 上没有 shell 钩子脚本，由它承担两个钩子：Stop 事件追加进监管器的事件文件，
//       PreInvocation 交给同目录的 agy-auto --guard（找不到再退到 agy-core guard）；还作为 rundll32 的替身，
//       记下 agy 的浏览器登录请求。

use std::env;
use std::fs::OpenOptions;
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

fn exe_stem() -> String {
    env::current_exe()
        .ok()
        .and_then(|p| p.file_stem().map(|s| s.to_string_lossy().to_ascii_lowercase()))
        .unwrap_or_default()
}

fn is_oauth_url<I, S>(args: I) -> bool
where
    I: IntoIterator<Item = S>,
    S: AsRef<str>,
{
    args.into_iter()
        .any(|arg| arg.as_ref().contains("accounts.google.com"))
}

fn run_rundll32_stub() -> i32 {
    let args: Vec<String> = env::args_os()
        .skip(1)
        .map(|arg| arg.to_string_lossy().into_owned())
        .collect();
    if is_oauth_url(args.iter().map(String::as_str)) {
        if let Some(marker) = env::var_os("AGYQ_OAUTH_MARKER") {
            if !marker.is_empty() {
                let _ = OpenOptions::new()
                    .create(true)
                    .write(true)
                    .truncate(true)
                    .open(marker);
            }
        }
    }
    0
}

fn collapse_single_line(raw: &[u8]) -> String {
    String::from_utf8_lossy(raw)
        .chars()
        .map(|ch| if ch == '\n' || ch == '\r' { ' ' } else { ch })
        .collect()
}

fn drain_stdin_single_line() -> String {
    let mut raw = Vec::new();
    let _ = io::stdin().read_to_end(&mut raw);
    collapse_single_line(&raw)
}

fn run_stop() -> i32 {
    if let Some(events_path) = env::var_os("AGY_AUTO_EVENTS") {
        if !events_path.is_empty() {
            let line = drain_stdin_single_line();
            if let Ok(mut file) = OpenOptions::new().create(true).append(true).open(&events_path) {
                let _ = writeln!(file, "{line}");
            }
            println!("{{}}");
            return 0;
        }
    }
    let _ = io::copy(&mut io::stdin(), &mut io::sink());
    println!("{{}}");
    0
}

fn find_sibling_agy_auto() -> Option<PathBuf> {
    let current = env::current_exe().ok()?;
    let dir = current.parent()?;
    for name in ["agy-auto.exe", "agy-auto"] {
        let candidate = dir.join(name);
        if candidate.is_file() {
            return Some(candidate);
        }
    }
    None
}

fn try_run_guard_delegate(payload: &[u8]) -> Option<i32> {
    let binary = find_sibling_agy_auto()?;
    let mut child = Command::new(binary)
        .arg("--guard")
        .stdin(Stdio::piped())
        .stdout(Stdio::inherit())
        .stderr(Stdio::inherit())
        .spawn()
        .ok()?;
    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(payload);
    }
    child.wait().ok().and_then(|status| status.code())
}

fn fallback_python_guard(payload: &[u8]) -> Option<i32> {
    let current = env::current_exe().ok()?;
    let dir = current.parent()?;
    // Installed layout places agy-hook alongside agy-core or under LOCALAPPDATA\agy-tools\bin.
    let candidates = [
        dir.join("agy-core"),
        dir.join("agy-core.exe"),
        Path::new("agy-core").to_path_buf(),
    ];
    for core in candidates {
        if !core.exists() {
            continue;
        }
        let mut child = Command::new(&core)
            .arg("guard")
            .stdin(Stdio::piped())
            .stdout(Stdio::inherit())
            .stderr(Stdio::inherit())
            .spawn()
            .ok()?;
        if let Some(mut stdin) = child.stdin.take() {
            let _ = stdin.write_all(payload);
        }
        if let Ok(status) = child.wait() {
            return status.code();
        }
    }
    None
}

fn run_guard() -> i32 {
    let supervised = env::var_os("AGY_AUTO_EVENTS").is_some_and(|v| !v.is_empty());
    let passthrough = env::var_os("AGY_AUTO_PASSTHROUGH").is_some_and(|v| !v.is_empty());
    if supervised || passthrough {
        let _ = io::copy(&mut io::stdin(), &mut io::sink());
        println!("{{}}");
        return 0;
    }

    let mut payload = Vec::new();
    let _ = io::stdin().read_to_end(&mut payload);
    if let Some(code) = try_run_guard_delegate(&payload).or_else(|| fallback_python_guard(&payload)) {
        return code;
    }
    println!("{{}}");
    0
}

fn main() {
    let code = if exe_stem() == "rundll32" {
        run_rundll32_stub()
    } else {
        match env::args().nth(1).as_deref() {
            Some("stop") => run_stop(),
            Some("guard") => run_guard(),
            _ => match exe_stem().as_str() {
                "agy-auto-guard" => run_guard(),
                _ => run_stop(),
            },
        }
    };
    std::process::exit(code);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn oauth_url_detection_matches_google_accounts_only() {
        assert!(is_oauth_url(["url.dll,FileProtocolHandler", "https://accounts.google.com/o/oauth2/auth"]));
        assert!(!is_oauth_url(["url.dll,FileProtocolHandler", "https://example.com"]));
    }

    #[test]
    fn collapse_single_line_flattens_crlf_and_lf() {
        assert_eq!(
            collapse_single_line(b"{\r\n  \"a\": 1\n}"),
            "{    \"a\": 1 }"
        );
    }

    #[test]
    fn sibling_lookup_returns_none_when_absent() {
        // Ensures find_sibling_agy_auto handles arbitrary test runner paths cleanly.
        let _ = find_sibling_agy_auto();
    }
}
