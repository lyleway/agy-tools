//! Cross-platform OS primitives isolated behind `cfg(unix)` / `cfg(windows)`.
//!
//! Keeps signal/process-tree termination, background window suppression, Windows Registry
//! environment lookup, and cache/updater command construction out of core application modules.

// [INPUT] 无项目内依赖
// [OUTPUT]
// - EnvMap: 子进程环境变量表
// - hide_console_window / detach_background: 子进程不弹控制台窗口、脱离控制终端的配置
// - terminate_pid / signal_session: 终止一个进程；向会话进程（组）发温和或强制的终止信号
// - status_dir / quota_cache_path / curl_command: 会话状态文件目录、额度缓存文件；系统自带 curl 的命令（环境完全由调用方给定）
// - windows_registry_path / python_not_windows_alias: Windows 注册表里的 PATH 目录（其它系统为空）；
//   判定 python.exe 是真实解释器而非应用商店的占位别名（仅 Windows）
// [POS] 跨平台原生原语层。集中收口 macOS 与 Windows 在信号、进程树、注册表环境与更新执行上的差异。

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::process::Command;

pub type EnvMap = HashMap<String, String>;

#[cfg(unix)]
pub fn hide_console_window(_command: &mut Command) {}

#[cfg(windows)]
pub fn hide_console_window(command: &mut Command) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    command.creation_flags(CREATE_NO_WINDOW);
}

#[cfg(unix)]
pub fn detach_background(command: &mut Command) {
    use std::os::unix::process::CommandExt;
    command.process_group(0);
}

#[cfg(windows)]
pub fn detach_background(command: &mut Command) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    const DETACHED_PROCESS: u32 = 0x0000_0008;
    const CREATE_NEW_PROCESS_GROUP: u32 = 0x0000_0200;
    command.creation_flags(CREATE_NO_WINDOW | DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP);
}

#[cfg(unix)]
pub fn terminate_pid(pid: u32) {
    if let Ok(pid) = i32::try_from(pid) {
        // SAFETY: plain signal delivery to a child process started by this app.
        unsafe { libc::kill(pid, libc::SIGTERM) };
    }
}

#[cfg(windows)]
pub fn terminate_pid(pid: u32) {
    kill_pid_win32(pid);
}

#[cfg(unix)]
pub fn signal_session(pid: u32, group: bool, force: bool) {
    let Ok(pid) = i32::try_from(pid) else {
        return;
    };
    let signum = if force { libc::SIGKILL } else { libc::SIGTERM };
    // SAFETY: plain signal delivery to a process (group) started and not yet reaped by this app.
    unsafe {
        if group {
            libc::killpg(pid, signum);
        } else {
            libc::kill(pid, signum);
        }
    }
}

#[cfg(windows)]
pub fn signal_session(pid: u32, group: bool, force: bool) {
    if group || force {
        let mut cmd = Command::new("taskkill");
        cmd.args(["/F", "/T", "/PID", &pid.to_string()]);
        hide_console_window(&mut cmd);
        let _ = cmd.status();
        kill_pid_win32(pid);
    } else {
        kill_pid_win32(pid);
    }
}

#[cfg(windows)]
fn kill_pid_win32(pid: u32) {
    use windows_sys::Win32::Foundation::CloseHandle;
    use windows_sys::Win32::System::Threading::{OpenProcess, TerminateProcess, PROCESS_TERMINATE};

    // SAFETY: valid Win32 handle obtained from OpenProcess is terminated and closed immediately.
    unsafe {
        let handle = OpenProcess(PROCESS_TERMINATE, 0, pid);
        if !handle.is_null() {
            let _ = TerminateProcess(handle, 1);
            let _ = CloseHandle(handle);
        }
    }
}

fn cache_dir(env: &EnvMap) -> PathBuf {
    #[cfg(windows)]
    {
        let local_app = env
            .get("LOCALAPPDATA")
            .filter(|s| !s.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                let home = env
                    .get("USERPROFILE")
                    .or_else(|| env.get("HOME"))
                    .map_or(".", String::as_str);
                Path::new(home).join("AppData").join("Local")
            });
        local_app.join("agy-tools").join("cache")
    }
    #[cfg(not(windows))]
    {
        let home = env.get("HOME").map_or("/", String::as_str);
        Path::new(home).join(".cache/agy-tools")
    }
}

pub fn status_dir(env: &EnvMap) -> PathBuf {
    cache_dir(env).join("app")
}

pub fn quota_cache_path(env: &EnvMap) -> PathBuf {
    cache_dir(env).join("quota_cache.json")
}

pub fn curl_command(env: &EnvMap) -> Command {
    #[cfg(windows)]
    let binary = env
        .get("SystemRoot")
        .or_else(|| env.get("WINDIR"))
        .map(|root| Path::new(root).join("System32").join("curl.exe"))
        .filter(|path| path.is_file())
        .unwrap_or_else(|| PathBuf::from("curl.exe"));
    #[cfg(not(windows))]
    let binary = PathBuf::from("/usr/bin/curl");

    let mut command = Command::new(binary);
    command.env_clear().envs(env);
    hide_console_window(&mut command);
    command
}

#[cfg(windows)]
pub fn windows_registry_path() -> Vec<String> {
    use windows_sys::Win32::System::Registry::{HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE};

    let mut dirs = Vec::new();
    for (root, subkey) in [
        (HKEY_CURRENT_USER, "Environment"),
        (
            HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
        ),
    ] {
        if let Some(raw) = reg_read_string(root, subkey, "Path") {
            let expanded = expand_windows_vars(&raw);
            for part in expanded.split(';').map(str::trim).filter(|p| !p.is_empty()) {
                dirs.push(part.to_string());
            }
        }
    }
    dirs
}

#[cfg(windows)]
fn reg_read_string(
    root: windows_sys::Win32::System::Registry::HKEY,
    subkey: &str,
    value_name: &str,
) -> Option<String> {
    use windows_sys::Win32::System::Registry::{
        RegCloseKey, RegOpenKeyExW, RegQueryValueExW, HKEY, KEY_READ, RRF_RT_ANY,
    };
    let _ = RRF_RT_ANY;
    let subkey_w: Vec<u16> = subkey.encode_utf16().chain(std::iter::once(0)).collect();
    let value_w: Vec<u16> = value_name.encode_utf16().chain(std::iter::once(0)).collect();
    let mut key: HKEY = std::ptr::null_mut();
    // SAFETY: FFI call with null-terminated UTF-16 buffers; handle is closed before return.
    let status = unsafe { RegOpenKeyExW(root, subkey_w.as_ptr(), 0, KEY_READ, &mut key) };
    if status != 0 {
        return None;
    }
    let mut bytes = 0u32;
    let mut reg_type = 0u32;
    let query_len = unsafe {
        RegQueryValueExW(
            key,
            value_w.as_ptr(),
            std::ptr::null_mut(),
            &mut reg_type,
            std::ptr::null_mut(),
            &mut bytes,
        )
    };
    if query_len != 0 || bytes == 0 {
        unsafe { RegCloseKey(key) };
        return None;
    }
    let mut buf = vec![0u16; (bytes as usize).div_ceil(2)];
    let ok = unsafe {
        RegQueryValueExW(
            key,
            value_w.as_ptr(),
            std::ptr::null_mut(),
            &mut reg_type,
            buf.as_mut_ptr().cast::<u8>(),
            &mut bytes,
        )
    };
    unsafe { RegCloseKey(key) };
    if ok != 0 {
        return None;
    }
    let len = buf.iter().position(|&c| c == 0).unwrap_or(buf.len());
    Some(String::from_utf16_lossy(&buf[..len]))
}

#[cfg(windows)]
fn expand_windows_vars(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut rest = input;
    while let Some(start) = rest.find('%') {
        out.push_str(&rest[..start]);
        let after = &rest[start + 1..];
        if let Some(end) = after.find('%') {
            let name = &after[..end];
            if !name.is_empty() {
                if let Some((_, val)) = std::env::vars().find(|(k, _)| k.eq_ignore_ascii_case(name))
                {
                    out.push_str(&val);
                } else {
                    out.push('%');
                    out.push_str(name);
                    out.push('%');
                }
            }
            rest = &after[end + 1..];
        } else {
            out.push('%');
            out.push_str(after);
            rest = "";
        }
    }
    out.push_str(rest);
    out
}

#[cfg(not(windows))]
#[allow(dead_code)]
pub fn windows_registry_path() -> Vec<String> {
    Vec::new()
}

#[cfg(windows)]
pub fn python_not_windows_alias(path: &Path) -> bool {
    if !path.is_file() {
        return false;
    }
    // Microsoft Store zero-byte reparse aliases sit under WindowsApps and open Store UI.
    let lowered = path.to_string_lossy().to_ascii_lowercase();
    !lowered.contains("\\microsoft\\windowsapps\\")
}
