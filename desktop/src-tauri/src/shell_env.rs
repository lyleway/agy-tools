//! The environment a terminal would give its programs.
//!
//! An app opened from Finder starts with a bare environment: no Homebrew on `PATH`, often no
//! locale. Everything the app launches (the core, the terminals) gets the user's login-shell
//! environment instead, resolved once.

// [INPUT]
// - proc::run (POS: 带期限的子进程)
// [OUTPUT]
// - get: 登录 shell 环境
// - home: 用户主目录
// [POS] 登录 shell 环境。取得用户登录 shell 的环境（补全 PATH 与 UTF-8 locale）并只解析一次，
//       核心与终端都以它启动。

#[cfg(windows)]
use crate::platform;
use crate::proc;
use std::collections::HashMap;
use std::path::Path;
use std::process::Command;
use std::sync::OnceLock;
use std::time::Duration;

pub type EnvMap = HashMap<String, String>;

const START: &str = "__AGY_ENV_START__";
const END: &str = "__AGY_ENV_END__";
const RESOLVE_TIMEOUT: Duration = Duration::from_secs(12);
/// Set by the shell itself on every run; carrying them over would misdescribe the new process.
#[cfg_attr(windows, allow(dead_code))]
const VOLATILE: [&str; 4] = ["_", "SHLVL", "PWD", "OLDPWD"];
#[cfg_attr(windows, allow(dead_code))]
const PREFERRED_PATH_DIRS: [&str; 2] = ["/opt/homebrew/bin", "/usr/local/bin"];
#[cfg_attr(windows, allow(dead_code))]
const SYSTEM_PATH_DIRS: [&str; 2] = ["/usr/bin", "/bin"];

static RESOLVED: OnceLock<EnvMap> = OnceLock::new();

/// The resolved environment; the first call may take a couple of seconds.
pub fn get() -> &'static EnvMap {
    RESOLVED.get_or_init(resolve)
}

pub fn home() -> String {
    let env = get();
    #[cfg(windows)]
    {
        return env
            .get("USERPROFILE")
            .or_else(|| env.get("HOME"))
            .filter(|s| !s.is_empty())
            .cloned()
            .unwrap_or_else(|| "C:\\".to_string());
    }
    #[cfg(not(windows))]
    {
        env.get("HOME").cloned().unwrap_or_else(|| "/".to_string())
    }
}

fn resolve() -> EnvMap {
    let mut env: EnvMap = std::env::vars().collect();
    #[cfg(windows)]
    {
        resolve_windows(&mut env);
        return env;
    }
    #[cfg(not(windows))]
    {
        match from_login_shell(&env) {
            Some(shell_env) => env.extend(shell_env),
            None => ensure_path(&mut env),
        }
        env.insert("TERM".into(), "xterm-256color".into());
        env.insert("COLORTERM".into(), "truecolor".into());
        ensure_utf8_locale(&mut env);
        env
    }
}

#[cfg(windows)]
fn resolve_windows(env: &mut EnvMap) {
    let home_dir = env
        .get("USERPROFILE")
        .or_else(|| env.get("HOME"))
        .cloned()
        .unwrap_or_default();
    let local_app = env
        .get("LOCALAPPDATA")
        .cloned()
        .unwrap_or_else(|| format!("{home_dir}\\AppData\\Local"));

    let mut extra_dirs = Vec::new();
    if !local_app.is_empty() {
        extra_dirs.push(format!("{local_app}\\agy-tools\\bin"));
        extra_dirs.push(format!("{local_app}\\agy\\bin"));
    }
    if !home_dir.is_empty() {
        extra_dirs.push(format!("{home_dir}\\.local\\bin"));
    }
    extra_dirs.extend(platform::windows_registry_path());

    let path_key = env
        .keys()
        .find(|k| k.eq_ignore_ascii_case("PATH"))
        .cloned()
        .unwrap_or_else(|| "PATH".to_string());
    let current = env.remove(&path_key).unwrap_or_default();
    let mut merged: Vec<String> = Vec::new();
    for dir in extra_dirs
        .into_iter()
        .chain(current.split(';').map(str::to_string))
    {
        let trimmed = dir.trim();
        if !trimmed.is_empty()
            && !merged
                .iter()
                .any(|existing| existing.eq_ignore_ascii_case(trimmed))
        {
            merged.push(trimmed.to_string());
        }
    }
    env.insert("PATH".into(), merged.join(";"));
    env.entry("PYTHONUTF8".into()).or_insert_with(|| "1".into());
    env.entry("PYTHONIOENCODING".into())
        .or_insert_with(|| "utf-8".into());
    env.entry("AGY_CLI_DISABLE_AUTO_UPDATE".into())
        .or_insert_with(|| "true".into());
    env.entry("TERM".into())
        .or_insert_with(|| "xterm-256color".into());
    env.entry("COLORTERM".into())
        .or_insert_with(|| "truecolor".into());
}

#[cfg_attr(windows, allow(dead_code))]
fn from_login_shell(base: &EnvMap) -> Option<EnvMap> {
    let shell = base
        .get("SHELL")
        .filter(|shell| Path::new(shell).is_file())
        .map_or("/bin/zsh", String::as_str);
    let script = format!("printf '{START}'; /usr/bin/env -0; printf '{END}'");
    let mut command = Command::new(shell);
    command.args(["-ilc", &script]);
    let output = proc::run(&mut command, RESOLVE_TIMEOUT).ok()?;
    parse_env_block(&String::from_utf8_lossy(&output.stdout))
}

/// The variables between the markers; whatever the shell's startup files print around them
/// is ignored. `None` when the block is incomplete.
#[cfg_attr(windows, allow(dead_code))]
fn parse_env_block(text: &str) -> Option<EnvMap> {
    let start = text.find(START)? + START.len();
    let block = &text[start..start + text[start..].find(END)?];
    let env: EnvMap = block
        .split('\0')
        .filter_map(|entry| entry.split_once('='))
        .filter(|(key, _)| !key.is_empty() && !VOLATILE.contains(key))
        .map(|(key, value)| (key.to_string(), value.to_string()))
        .collect();
    (!env.is_empty()).then_some(env)
}

/// Without the login shell's `PATH`: Homebrew's tools first (the system Python is too old for
/// the core), the system directories last.
#[cfg_attr(windows, allow(dead_code))]
fn ensure_path(env: &mut EnvMap) {
    let current = env.get("PATH").cloned().unwrap_or_default();
    let present: Vec<&str> = current.split(':').filter(|dir| !dir.is_empty()).collect();
    let absent = |dirs: &[&'static str]| -> Vec<&'static str> {
        dirs.iter()
            .copied()
            .filter(|dir| !present.contains(dir))
            .collect()
    };
    let mut dirs = absent(&PREFERRED_PATH_DIRS);
    dirs.extend(present.iter().copied());
    dirs.extend(absent(&SYSTEM_PATH_DIRS));
    env.insert("PATH".into(), dirs.join(":"));
}

#[cfg_attr(windows, allow(dead_code))]
fn ensure_utf8_locale(env: &mut EnvMap) {
    let utf8 = |key: &str| {
        env.get(key).is_some_and(|value| {
            let lowered = value.to_lowercase();
            lowered.contains("utf-8") || lowered.contains("utf8")
        })
    };
    if !utf8("LC_ALL") && !utf8("LANG") {
        env.remove("LC_ALL");
        env.insert("LANG".into(), "en_US.UTF-8".into());
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(not(windows))]
    #[test]
    fn parses_only_the_marked_block() {
        let text = format!("motd noise\n{START}A=1\0B=x=y\0C=line1\nline2\0{END}trailing");
        let env = parse_env_block(&text).expect("complete block");
        assert_eq!(env["A"], "1");
        assert_eq!(env["B"], "x=y");
        assert_eq!(env["C"], "line1\nline2");
        assert_eq!(env.len(), 3);
    }

    #[cfg(not(windows))]
    #[test]
    fn drops_volatile_variables() {
        let text = format!("{START}PATH=/bin\0SHLVL=3\0PWD=/tmp\0_=/usr/bin/env\0{END}");
        let env = parse_env_block(&text).expect("complete block");
        assert_eq!(env.keys().collect::<Vec<_>>(), vec!["PATH"]);
    }

    #[cfg(not(windows))]
    #[test]
    fn rejects_an_incomplete_block() {
        assert!(parse_env_block(&format!("{START}A=1\0")).is_none());
        assert!(parse_env_block("nothing here").is_none());
        assert!(parse_env_block(&format!("{START}{END}")).is_none());
    }

    #[cfg(not(windows))]
    #[test]
    fn fallback_path_puts_homebrew_first_and_system_directories_last() {
        let mut env = EnvMap::from([("PATH".to_string(), "/custom/bin:/usr/bin".to_string())]);
        ensure_path(&mut env);
        assert_eq!(
            env["PATH"],
            "/opt/homebrew/bin:/usr/local/bin:/custom/bin:/usr/bin:/bin"
        );
    }

    #[cfg(not(windows))]
    #[test]
    fn locale_is_forced_to_utf8_only_when_needed() {
        let mut env = EnvMap::from([("LANG".to_string(), "zh_CN.UTF-8".to_string())]);
        ensure_utf8_locale(&mut env);
        assert_eq!(env["LANG"], "zh_CN.UTF-8");

        let mut bare = EnvMap::from([("LC_ALL".to_string(), "C".to_string())]);
        ensure_utf8_locale(&mut bare);
        assert_eq!(bare["LANG"], "en_US.UTF-8");
        assert!(!bare.contains_key("LC_ALL"));
    }

    #[cfg(windows)]
    #[test]
    fn resolves_windows_python_and_utf8_env() {
        let mut env = EnvMap::from([("USERPROFILE".into(), r"C:\Users\tester".into())]);
        resolve_windows(&mut env);
        assert_eq!(env["PYTHONUTF8"], "1");
        assert_eq!(env["PYTHONIOENCODING"], "utf-8");
        assert!(env["PATH"].contains(r"agy-tools\bin"));
    }

    #[test]
    fn resolves_a_usable_environment_from_the_real_shell() {
        let env = get();
        assert!(env.get("PATH").is_some_and(|path| !path.is_empty()));
        assert_eq!(env["TERM"], "xterm-256color");
    }
}
