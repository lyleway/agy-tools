//! What the window can ask about the terminal side of the tools: the commands in the shell, what
//! a session shows, and the move from agy-bar.
//!
//! Each is the matching `agy-core` command. Failures are plain sentences for the user.

// [INPUT]
// - commands::blocking (POS: 窗口命令)
// - core::run_json, run_json_within (POS: Python 核心调用)
// [OUTPUT]
// - terminal_status / terminal_install / terminal_uninstall: 终端命令与 agy 函数的现状、装上、移除
// - display_settings / set_display: 会话是否显示 HUD 与终端标题；改其中一项
// - compaction_settings / set_compaction: 会话自动压缩阈值采用推荐 70% 还是跟随 agy 默认
// - migration_preview / migration_apply / migration_rollback: 从 agy-bar 迁移的预览、执行与撤销
// [POS] 终端相关的窗口命令。把终端命令、会话显示、上下文压缩阈值和从 agy-bar 迁移这几类设置转交
//       核心的对应命令；任何会等待进程的工作都不占主线程。

use crate::commands::blocking;
use crate::core;
use serde_json::{json, Value};
use std::time::Duration;

/// Reading a login can make the system ask the user for permission, and the user may be away.
const MIGRATION_TIMEOUT: Duration = Duration::from_secs(600);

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

/// `migrate` as the app asks for it: JSON, a preview unless `apply`, accounts only when the user
/// wants agy-bar left as it is.
fn migrate_args(apply: bool, accounts_only: bool) -> Vec<&'static str> {
    let mut args = vec!["migrate", "--json"];
    if apply {
        args.push("--apply");
    }
    if accounts_only {
        args.push("--accounts-only");
    }
    args
}

#[tauri::command]
pub async fn migration_preview(accounts_only: bool) -> Result<Value, String> {
    blocking(move || core::run_json(&migrate_args(false, accounts_only))).await
}

#[tauri::command]
pub async fn migration_apply(accounts_only: bool) -> Result<Value, String> {
    blocking(move || core::run_json_within(&migrate_args(true, accounts_only), MIGRATION_TIMEOUT))
        .await
}

#[tauri::command]
pub async fn migration_rollback() -> Result<Value, String> {
    blocking(|| core::run_json(&["migrate", "--rollback", "--json"])).await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_migration_is_a_preview_until_the_user_says_go() {
        assert_eq!(migrate_args(false, false), ["migrate", "--json"]);
        assert_eq!(migrate_args(true, false), ["migrate", "--json", "--apply"]);
    }

    #[test]
    fn leaving_agy_bar_installed_is_asked_for_by_name() {
        assert_eq!(
            migrate_args(false, true),
            ["migrate", "--json", "--accounts-only"]
        );
        assert_eq!(
            migrate_args(true, true),
            ["migrate", "--json", "--apply", "--accounts-only"]
        );
    }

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

    #[test]
    fn waiting_for_a_permission_dialog_is_given_time() {
        assert!(MIGRATION_TIMEOUT >= Duration::from_secs(300));
    }
}
