//! The Python core (`agy-core`): where it lives and how short commands are run.

// [INPUT]
// - platform::hide_console_window, python_not_windows_alias (POS: 跨平台原生原语层)
// - proc::run (POS: 带期限的子进程)
// - shell_env::get, home, EnvMap (POS: 登录 shell 环境)
// [OUTPUT]
// - locate: 定位 agy-core
// - command: 带登录 shell 环境的核心命令
// - command_with_env: 带指定环境变量的核心命令
// - invocation_with_env: 核心的启动程序与参数（Windows 上经 Python 运行），供终端会话启动
// - run_json / run_json_with_env / run_json_within: 运行短命令并解析其输出的 JSON（最后一个可指定等多久）
// [POS] Python 核心调用。找到 agy-core（应用包内，开发版回退到源码目录），以用户的登录 shell
//       环境运行短命令并取回 JSON。

use crate::{platform, proc, shell_env};
use serde_json::Value;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Duration;

const SHORT_COMMAND_TIMEOUT: Duration = Duration::from_secs(90);
const MISSING: &str = "找不到 Agy 核心组件，请重新安装应用";
const PYTHON_MISSING: &str = "找不到可用的 Python 3.10+ 运行环境，请重新安装桌面版或安装 Python";
const UNREADABLE: &str = "Agy 核心组件没有返回有效结果，请重新打开应用后再试";
const FAILED: &str = "Agy 核心组件运行失败，请重新打开应用后再试";

#[cfg(target_os = "macos")]
const BUNDLED_CORE: &str = "Resources/core/bin/agy-core";
#[cfg(not(target_os = "macos"))]
const BUNDLED_CORE: &str = "core/bin/agy-core";

fn bundled_core(executable: &Path) -> Option<PathBuf> {
    #[cfg(target_os = "macos")]
    {
        Some(executable.parent()?.parent()?.join(BUNDLED_CORE))
    }
    #[cfg(not(target_os = "macos"))]
    {
        Some(executable.parent()?.join(BUNDLED_CORE))
    }
}

/// The core inside the app bundle; development builds also fall back to the sources.
fn candidates() -> Vec<PathBuf> {
    let mut found: Vec<PathBuf> = std::env::current_exe()
        .ok()
        .and_then(|executable| bundled_core(&executable))
        .into_iter()
        .collect();
    if cfg!(debug_assertions) {
        found.push(Path::new(env!("CARGO_MANIFEST_DIR")).join("../../bin/agy-core"));
    }
    found
}

pub fn locate() -> Result<PathBuf, String> {
    candidates()
        .into_iter()
        .find(|path| path.is_file())
        .ok_or_else(|| MISSING.to_string())
}

/// Resolves `(program, argv)` to run `agy-core` cleanly on both POSIX and Windows.
///
/// Windows cannot execute extensionless shebang scripts directly, so we invoke either the
/// bundled portable Python runtime or a non-Store `python.exe` on `PATH` with `agy-core`
/// as argv[1].
pub fn invocation_with_env(
    args: &[&str],
    env: &shell_env::EnvMap,
) -> Result<(PathBuf, Vec<String>), String> {
    let script = locate()?;
    #[cfg(windows)]
    {
        let python = locate_windows_python(env).ok_or_else(|| PYTHON_MISSING.to_string())?;
        let mut full_args = Vec::with_capacity(args.len() + 1);
        full_args.push(script.to_string_lossy().into_owned());
        full_args.extend(args.iter().map(|s| (*s).to_string()));
        Ok((python, full_args))
    }
    #[cfg(not(windows))]
    {
        let _ = (env, PYTHON_MISSING);
        Ok((script, args.iter().map(|s| (*s).to_string()).collect()))
    }
}

#[cfg(windows)]
fn locate_windows_python(env: &shell_env::EnvMap) -> Option<PathBuf> {
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            let bundled = dir.join("core").join("python").join("python.exe");
            if platform::python_not_windows_alias(&bundled) {
                return Some(bundled);
            }
        }
    }
    if cfg!(debug_assertions) {
        let dev_venv = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../.venv/Scripts/python.exe");
        if platform::python_not_windows_alias(&dev_venv) {
            return Some(dev_venv);
        }
    }
    let path_var = env
        .iter()
        .find(|(k, _)| k.eq_ignore_ascii_case("PATH"))
        .map(|(_, v)| v.as_str())
        .unwrap_or("");
    for dir in path_var.split(';').filter(|d| !d.is_empty()) {
        for name in ["python.exe", "python3.exe"] {
            let candidate = Path::new(dir).join(name);
            if platform::python_not_windows_alias(&candidate) {
                return Some(candidate);
            }
        }
    }
    None
}

/// A core invocation with the given environment, ready to be spawned.
pub fn command_with_env(args: &[&str], env: &shell_env::EnvMap) -> Result<Command, String> {
    let (program, full_args) = invocation_with_env(args, env)?;
    let mut command = Command::new(program);
    command
        .args(&full_args)
        .env_clear()
        .envs(env)
        .current_dir(shell_env::home());
    platform::hide_console_window(&mut command);
    Ok(command)
}

/// A core invocation with the user's login environment, ready to be spawned.
pub fn command(args: &[&str]) -> Result<Command, String> {
    command_with_env(args, shell_env::get())
}

/// Runs a short command and returns the JSON object it printed.
pub fn run_json(args: &[&str]) -> Result<Value, String> {
    run_json_within(args, SHORT_COMMAND_TIMEOUT)
}

/// Like `run_json`, for a command that may wait on the user (a system dialog) for a long time.
pub fn run_json_within(args: &[&str], timeout: Duration) -> Result<Value, String> {
    run_json_command(args, command(args)?, timeout)
}

/// Runs a short command with a caller-built environment (for example the app proxy).
pub fn run_json_with_env(args: &[&str], env: &shell_env::EnvMap) -> Result<Value, String> {
    run_json_command(args, command_with_env(args, env)?, SHORT_COMMAND_TIMEOUT)
}

fn run_json_command(
    args: &[&str],
    mut command: Command,
    timeout: Duration,
) -> Result<Value, String> {
    let output = proc::run(&mut command, timeout).map_err(|error| {
        eprintln!("agy-core {args:?}: {error}");
        match error.kind() {
            std::io::ErrorKind::NotFound | std::io::ErrorKind::PermissionDenied => {
                MISSING.to_string()
            }
            _ => FAILED.to_string(),
        }
    })?;
    interpret(output.status.success(), &output.stdout, &output.stderr)
}

/// The answer in the last line of stdout. The core reports failures as `{"error": "..."}`,
/// already worded for the user; anything else it prints (a Python traceback) stays in the log.
fn interpret(success: bool, stdout: &[u8], stderr: &[u8]) -> Result<Value, String> {
    let text = String::from_utf8_lossy(stdout);
    let parsed = text
        .lines()
        .rev()
        .find(|line| !line.trim().is_empty())
        .and_then(|line| serde_json::from_str::<Value>(line).ok());
    match parsed {
        Some(value) => match value.get("error").and_then(Value::as_str) {
            Some(message) => Err(message.to_string()),
            None if success => Ok(value),
            None => Err(FAILED.to_string()),
        },
        None => {
            eprintln!(
                "agy-core: unreadable output: {}",
                String::from_utf8_lossy(stderr)
            );
            Err(UNREADABLE.to_string())
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn returns_the_last_json_line() {
        let value = interpret(true, b"warning\n{\"ok\": true}\n\n", b"").expect("ok");
        assert_eq!(value["ok"], true);
    }

    #[test]
    fn surfaces_the_cores_own_error_message() {
        let error = interpret(false, "{\"error\": \"账号不存在\"}\n".as_bytes(), b"").unwrap_err();
        assert_eq!(error, "账号不存在");
    }

    #[test]
    fn keeps_tracebacks_out_of_the_message() {
        let error = interpret(false, b"", b"Traceback (most recent call last): ...").unwrap_err();
        assert_eq!(error, UNREADABLE);
    }

    #[test]
    fn a_failing_exit_without_an_error_field_is_a_failure() {
        assert_eq!(interpret(false, b"{\"fine\": 1}", b"").unwrap_err(), FAILED);
    }

    #[test]
    fn the_bundled_core_sits_in_the_app_resources() {
        #[cfg(target_os = "macos")]
        {
            let executable = Path::new("/Applications/Agy 管家.app/Contents/MacOS/agy-manager");
            assert_eq!(
                bundled_core(executable).as_deref(),
                Some(Path::new(
                    "/Applications/Agy 管家.app/Contents/Resources/core/bin/agy-core"
                ))
            );
        }
        #[cfg(windows)]
        {
            let executable = Path::new(r"C:\Users\me\AppData\Local\Agy 管家\agy-manager.exe");
            assert_eq!(
                bundled_core(executable).as_deref(),
                Some(Path::new(
                    r"C:\Users\me\AppData\Local\Agy 管家\core\bin\agy-core"
                ))
            );
        }
    }

    #[test]
    fn the_bundle_configuration_puts_the_core_where_it_is_looked_for() {
        let config: Value =
            serde_json::from_str(include_str!("../tauri.conf.json")).expect("valid config");
        let target = config["bundle"]["resources"]["../../bin/agy-core"]
            .as_str()
            .expect("the core is listed as a bundle resource");
        #[cfg(target_os = "macos")]
        let expected = Path::new(BUNDLED_CORE).strip_prefix("Resources").ok();
        #[cfg(not(target_os = "macos"))]
        let expected = Some(Path::new(BUNDLED_CORE));
        assert_eq!(expected, Some(Path::new(target)));
        // The hook scripts ship beside the core so the app can install them itself, and so does
        // `agy-auto`, which a hook asks to answer a command typed into a session and which the
        // terminal commands link to.
        for script in ["agy-auto", "agy-auto-hook", "agy-auto-guard"] {
            assert_eq!(
                config["bundle"]["resources"][format!("../../bin/{script}")].as_str(),
                Some(format!("core/bin/{script}").as_str())
            );
        }
    }

    #[test]
    fn a_development_build_finds_the_core_in_the_sources() {
        assert!(locate().is_ok());
    }

    // Construction only: spawning the core needs a Python the test runner may not have.
    #[cfg(not(windows))]
    #[test]
    fn an_env_built_invocation_names_the_core_and_the_command() {
        let env = shell_env::EnvMap::new();
        let (program, args) = invocation_with_env(&["agy-version"], &env).expect("invocation");
        assert!(program.ends_with("bin/agy-core"));
        assert_eq!(args, ["agy-version"]);
    }
}
