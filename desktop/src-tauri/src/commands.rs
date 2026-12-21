//! What the window can ask the backend to do.
//!
//! Anything that can wait on a process or on the login shell runs off the main thread.
//! Failures are plain sentences for the user.

// [INPUT]
// - core::run_json (POS: Python 核心调用)
// - proxy::AppProxy, env_with_proxy (POS: 网络代理支持)
// - sessions::NewSession, Sessions (POS: 终端会话管理)
// - shell_env::home (POS: 登录 shell 环境)
// - stream::Kind, Started, Streams (POS: 流式核心命令)
// - tray::show_main_window, TRAY_WINDOW_LABEL, TraySummary, update (POS: 状态栏托盘)
// - updater::UpdateInfo, Updater (POS: 应用内更新器)
// [OUTPUT]
// - health / install_hook / accounts / conversations / conversation_model / set_rotation_group /
//   remove_account: 转交核心的短命令
// - switch_app: 让 Antigravity 桌面应用改用某个账号（原地切换，必要时退出重开，都由核心完成）
// - set_app_auto_group: 选定 Antigravity 桌面应用自动换号用的轮换分组（空则关闭）
// - set_default_proxy: 更新应用默认代理
// - start_refresh / start_add_account / submit_auth_code / cancel_add_account: 流式任务
// - start_app_auto / stop_app_auto: 开始、停止看管 Antigravity 应用账号额度的长任务
// - create_session / write_session / resize_session / close_session / running_sessions: 终端会话
// - check_update / prepare_update / apply_update: 检查、下载并应用版本更新
// - agy_version: 本机 agy CLI 版本与最新版（经核心，带应用默认代理）
// - default_directory / quit_app: 用户主目录与退出应用
// - update_tray / show_main: 更新托盘图标的提示文字；收起托盘悬浮窗并唤起主窗口
// [POS] 窗口命令。窗口能让后端做的事：短命令转交核心，流式任务与终端会话交给各自的管理器；
//       任何会等待进程或登录 shell 的工作都不占主线程，失败以用户能读懂的句子返回。

use crate::core;
use crate::proxy::AppProxy;
use crate::sessions::{NewSession, Sessions};
use crate::shell_env;
use crate::stream::{Kind, Started, Streams};
use crate::updater::{self, UpdateInfo, Updater};
use serde_json::{json, Value};
use tauri::ipc::{Channel, InvokeResponseBody};
use tauri::{AppHandle, Manager, State};

async fn blocking<T, F>(job: F) -> Result<T, String>
where
    T: Send + 'static,
    F: FnOnce() -> Result<T, String> + Send + 'static,
{
    tauri::async_runtime::spawn_blocking(job)
        .await
        .map_err(|_| "应用内部出错，请重新打开后再试".to_string())?
}

#[tauri::command]
pub async fn health() -> Result<Value, String> {
    blocking(|| core::run_json(&["health"])).await
}

/// The installed agy version and the newest one, asked of the core with the app proxy
/// applied so the manifest lookup follows the user's proxy setting.
#[tauri::command]
pub async fn agy_version(app_proxy: State<'_, AppProxy>) -> Result<Value, String> {
    let proxy_url = app_proxy.get();
    blocking(move || {
        let env = crate::proxy::env_with_proxy(shell_env::get(), &proxy_url)?;
        core::run_json_with_env(&["agy-version"], &env)
    })
    .await
}

#[tauri::command]
pub async fn install_hook() -> Result<Value, String> {
    blocking(|| core::run_json(&["install-hook"])).await
}

#[tauri::command]
pub async fn accounts() -> Result<Value, String> {
    blocking(|| core::run_json(&["accounts"])).await
}

#[tauri::command]
pub async fn open_antigravity() -> Result<(), String> {
    blocking(|| core::run_json(&["app-open"]).map(|_| ())).await
}

#[tauri::command]
pub async fn conversations() -> Result<Value, String> {
    blocking(|| core::run_json(&["conversations"])).await
}

#[tauri::command]
pub async fn conversation_model(id: String) -> Result<Value, String> {
    blocking(move || core::run_json(&["conversation-model", &id])).await
}

/// `--name=value` keeps a group name that starts with a dash from being read as an option; an
/// empty name takes the account out of its group.
fn group_args(email: &str, group: &str) -> Vec<String> {
    vec![
        "group".to_string(),
        email.to_string(),
        format!("--name={group}"),
    ]
}

#[tauri::command]
pub async fn set_rotation_group(email: String, group: String) -> Result<Value, String> {
    blocking(move || {
        let args = group_args(&email, &group);
        let arg_refs: Vec<&str> = args.iter().map(String::as_str).collect();
        core::run_json(&arg_refs)
    })
    .await
}

#[tauri::command]
pub async fn remove_account(email: String) -> Result<Value, String> {
    blocking(move || core::run_json(&["remove", &email])).await
}

/// A running Antigravity is quit only when the flag is given, so the user's consent is always
/// named explicitly.
fn app_switch_args(email: &str, quit_running: bool) -> Vec<&str> {
    let mut args = vec!["app-switch", email];
    if quit_running {
        args.push("--quit-running");
    }
    args
}

#[tauri::command]
pub async fn switch_app(email: String, quit_running: bool) -> Result<Value, String> {
    blocking(move || core::run_json(&app_switch_args(&email, quit_running))).await
}

/// `--name=value` here too; an empty name turns the app's automatic switching off.
fn app_auto_group_args(group: &str) -> Vec<String> {
    vec!["app-auto-group".to_string(), format!("--name={group}")]
}

#[tauri::command]
pub async fn set_app_auto_group(group: String) -> Result<Value, String> {
    blocking(move || {
        let args = app_auto_group_args(&group);
        let arg_refs: Vec<&str> = args.iter().map(String::as_str).collect();
        core::run_json(&arg_refs)
    })
    .await
}

#[tauri::command]
pub async fn default_directory() -> Result<String, String> {
    blocking(|| Ok(shell_env::home())).await
}

#[tauri::command]
pub fn set_default_proxy(app_proxy: State<'_, AppProxy>, proxy: String) -> Result<String, String> {
    app_proxy.set(&proxy)
}

#[tauri::command]
pub async fn start_refresh(
    app: AppHandle,
    app_proxy: State<'_, AppProxy>,
    force: bool,
    email: Option<String>,
) -> Result<(), String> {
    let proxy_url = app_proxy.get();
    blocking(move || {
        let mut args: Vec<String> = vec!["refresh".to_string()];
        if force {
            args.push("--force".to_string());
        }
        if let Some(target) = email
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
        {
            args.push("--email".to_string());
            args.push(target);
        }
        let arg_refs: Vec<&str> = args.iter().map(String::as_str).collect();
        app.state::<Streams>()
            .start(&app, Kind::Refresh, &arg_refs, &proxy_url)
            .map(|_| ())
    })
    .await
}

#[tauri::command]
pub async fn start_add_account(
    app: AppHandle,
    app_proxy: State<'_, AppProxy>,
) -> Result<(), String> {
    let proxy_url = app_proxy.get();
    blocking(move || {
        match app
            .state::<Streams>()
            .start(&app, Kind::AddAccount, &["add-account"], &proxy_url)?
        {
            Started::Launched => Ok(()),
            Started::AlreadyRunning => Err("已有一个添加账号的流程正在进行".to_string()),
        }
    })
    .await
}

#[tauri::command]
pub fn submit_auth_code(streams: State<'_, Streams>, code: String) -> Result<(), String> {
    let message = json!({ "cmd": "code", "value": code });
    if streams.send(Kind::AddAccount, &message) {
        Ok(())
    } else {
        Err("添加账号的流程已经结束，请重新开始".to_string())
    }
}

#[tauri::command]
pub fn cancel_add_account(streams: State<'_, Streams>) {
    streams.send(Kind::AddAccount, &json!({ "cmd": "cancel" }));
}

/// Starting it again while it runs changes nothing.
#[tauri::command]
pub async fn start_app_auto(app: AppHandle, app_proxy: State<'_, AppProxy>) -> Result<(), String> {
    let proxy_url = app_proxy.get();
    blocking(move || {
        app.state::<Streams>()
            .start(&app, Kind::AppAuto, &["app-auto"], &proxy_url)
            .map(|_| ())
    })
    .await
}

#[tauri::command]
pub fn stop_app_auto(streams: State<'_, Streams>) {
    streams.stop(Kind::AppAuto);
}

#[tauri::command]
pub async fn create_session(
    app: AppHandle,
    request: NewSession,
    on_data: Channel<InvokeResponseBody>,
) -> Result<String, String> {
    blocking(move || app.state::<Sessions>().create(&app, &request, on_data)).await
}

#[tauri::command]
pub fn write_session(sessions: State<'_, Sessions>, id: String, data: String) {
    sessions.write(&id, &data);
}

#[tauri::command]
pub fn resize_session(sessions: State<'_, Sessions>, id: String, cols: u16, rows: u16) {
    sessions.resize(&id, cols, rows);
}

#[tauri::command]
pub fn close_session(sessions: State<'_, Sessions>, id: String) {
    sessions.close(&id);
}

#[tauri::command]
pub fn running_sessions(sessions: State<'_, Sessions>) -> usize {
    sessions.running()
}

#[tauri::command]
pub fn quit_app(app: AppHandle) {
    app.exit(0);
}

#[tauri::command]
pub fn update_tray(app: AppHandle, summary: crate::tray::TraySummary) {
    crate::tray::update(&app, &summary);
}

#[tauri::command]
pub fn show_main(app: AppHandle) {
    if let Some(tray) = app.get_webview_window(crate::tray::TRAY_WINDOW_LABEL) {
        let _ = tray.hide();
    }
    crate::tray::show_main_window(&app);
}

#[tauri::command]
pub async fn check_update(app_proxy: State<'_, AppProxy>) -> Result<Option<UpdateInfo>, String> {
    let proxy_url = app_proxy.get();
    blocking(move || updater::check(&proxy_url)).await
}

#[tauri::command]
pub async fn prepare_update(
    app: AppHandle,
    app_proxy: State<'_, AppProxy>,
    info: UpdateInfo,
) -> Result<String, String> {
    let proxy_url = app_proxy.get();
    blocking(move || app.state::<Updater>().prepare(info, &proxy_url)).await
}

#[tauri::command]
pub fn apply_update(app: AppHandle) -> Result<(), String> {
    app.state::<Updater>().spawn_apply()?;
    app.state::<Sessions>().shutdown();
    app.state::<Streams>().shutdown();
    app.exit(0);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_running_app_is_quit_only_when_the_user_agreed() {
        assert_eq!(
            app_switch_args("a@gmail.com", false),
            ["app-switch", "a@gmail.com"]
        );
        assert_eq!(
            app_switch_args("a@gmail.com", true),
            ["app-switch", "a@gmail.com", "--quit-running"]
        );
    }

    #[test]
    fn the_apps_group_name_is_one_argument_too() {
        assert_eq!(app_auto_group_args("Pro"), ["app-auto-group", "--name=Pro"]);
        assert_eq!(app_auto_group_args("-x"), ["app-auto-group", "--name=-x"]);
        assert_eq!(app_auto_group_args(""), ["app-auto-group", "--name="]);
    }

    #[test]
    fn a_group_name_is_one_argument_whatever_it_starts_with() {
        assert_eq!(
            group_args("a@x.com", "Pro"),
            ["group", "a@x.com", "--name=Pro"]
        );
        assert_eq!(
            group_args("a@x.com", "-x"),
            ["group", "a@x.com", "--name=-x"]
        );
        assert_eq!(group_args("a@x.com", ""), ["group", "a@x.com", "--name="]);
    }
}
