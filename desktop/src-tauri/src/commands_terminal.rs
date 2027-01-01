//! What the window can ask about the terminal side of the tools: the commands in the shell and
//! what a session shows.
//!
//! Each is the matching `agy-core` command. Failures are plain sentences for the user.

// [INPUT]
// - commands::blocking (POS: 窗口命令)
// - core::run_json (POS: Python 核心调用)
// [OUTPUT]
// - terminal_status / terminal_install / terminal_uninstall: 终端命令与 agy 函数的现状、装上、移除
// - display_settings / set_display: 会话是否显示 HUD 与终端标题；改其中一项
// - compaction_settings / set_compaction: 会话自动压缩阈值采用推荐 70% 还是跟随 agy 默认
// [POS] 终端相关的窗口命令。把终端命令、会话显示与上下文压缩阈值这几类设置转交核心的对应命令；
//       任何会等待进程的工作都不占主线程。

use crate::commands::blocking;
use crate::core;
use serde_json::{json, Value};

#[tauri::command]
pub async fn terminal_status() -> Result<Value, String> {
    blocking(|| core::run_json(&["terminal", "status"])).await
}

#[tauri::command]
pub async fn terminal_install() -> Result<Value, String> {
    blocking(|| core::run_json(&["terminal", "install"])).await
}

#[tauri::command]
pub async fn terminal_uninstall() -> Result<Value, String> {
    blocking(|| core::run_json(&["terminal", "uninstall"])).await
}

#[tauri::command]
pub async fn display_settings() -> Result<Value, String> {
    blocking(|| {
        let hud = core::run_json(&["hud"])?;
        let title = core::run_json(&["title"])?;
        Ok(json!({ "hud": hud["enabled"], "title": title["enabled"] }))
    })
    .await
}

/// The core command that switches `item` on or off; only the two things a session shows.
fn display_args(item: &str, enabled: bool) -> Result<[&'static str; 2], String> {
    let command = match item {
        "hud" => "hud",
        "title" => "title",
        _ => return Err("没有这个设置".to_string()),
    };
    Ok([command, if enabled { "on" } else { "off" }])
}

#[tauri::command]
pub async fn set_display(item: String, enabled: bool) -> Result<Value, String> {
    blocking(move || core::run_json(&display_args(&item, enabled)?)).await
}

#[tauri::command]
pub async fn compaction_settings() -> Result<Value, String> {
    blocking(|| core::run_json(&["compaction"])).await
}

/// The core command for a compaction choice; only the two supported modes are passed through.
fn compaction_mode(mode: &str) -> Result<&'static str, String> {
    match mode {
        "recommended" => Ok("recommended"),
        "default" => Ok("default"),
        _ => Err("没有这个设置".to_string()),
    }
}

#[tauri::command]
pub async fn set_compaction(mode: String) -> Result<Value, String> {
    blocking(move || core::run_json(&["compaction", compaction_mode(&mode)?])).await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_what_a_session_shows_can_be_switched() {
        assert_eq!(display_args("hud", true), Ok(["hud", "on"]));
        assert_eq!(display_args("title", false), Ok(["title", "off"]));
        assert!(display_args("proxy", true).is_err());
        assert!(display_args("--help", true).is_err());
    }

    #[test]
    fn only_supported_compaction_modes_are_passed_through() {
        assert_eq!(compaction_mode("recommended"), Ok("recommended"));
        assert_eq!(compaction_mode("default"), Ok("default"));
        assert!(compaction_mode("70%").is_err());
        assert!(compaction_mode("--help").is_err());
    }
}
