//! What the window can ask the backend to do.
//!
//! Anything that can wait on a process or on the login shell runs off the main thread.
//! Failures are plain sentences for the user.

// [INPUT]
// - core::run_json (POS: Python 核心调用)
// - proxy::online_env (POS: 网络代理支持)
// - sessions::Attached, NewSession, Sessions (POS: 终端会话管理)
// - shell_env::home (POS: 登录 shell 环境)
// - stream::Kind, Started, Streams (POS: 流式核心命令)
// - tray::request_quit, show_main_window, TRAY_WINDOW_LABEL, TraySummary, update (POS: 状态栏托盘)
// - updater::UpdateInfo, Updater (POS: 应用内更新器)
// [OUTPUT]
// - health / install_hook / accounts / conversations / conversation_model / set_rotation_group /
//   set_weight / set_alias / set_subscription / remove_account: 转交核心的短命令
// - usage_report: 今天、近 7 天、近 30 天与全部时间的用量统计（经核心 `stats --all-periods`，一次读完）
// - switch_app: 让 Antigravity 桌面应用改用某个账号（原地切换，必要时退出重开，都由核心完成）
// - set_app_auto_group: 选定 Antigravity 桌面应用自动换号用的轮换分组（空则关闭）
// - start_refresh / start_add_account / submit_auth_code / cancel_add_account: 流式任务
// - start_app_auto / stop_app_auto: 开始、停止看管 Antigravity 应用账号额度的长任务
// - create_session / write_session / resize_session / close_session / delete_session /
//   running_sessions / live_session_ids / attach_session / swap_session: 终端会话与对话删除
// - check_update / prepare_update / apply_update: 检查、下载并应用版本更新
// - agy_version: 本机 agy CLI 版本与最新版（经核心，代理由核心的设置决定）
// - default_directory / quit_app: 用户主目录与退出应用
// - update_tray / show_main / request_quit: 更新托盘图标的提示文字；唤起主窗口；
//   让主窗口执行统一的退出确认流程
// [POS] 窗口命令。窗口能让后端做的事：短命令转交核心，流式任务与终端会话交给各自的管理器；
//       任何会等待进程或登录 shell 的工作都不占主线程，失败以用户能读懂的句子返回。

use crate::core;
use crate::proxy;
use crate::sessions::{Attached, NewSession, Sessions};
use crate::shell_env;
use crate::stream::{Kind, Started, Streams};
use crate::updater::{self, UpdateInfo, Updater};
use serde_json::{json, Value};
use tauri::ipc::{Channel, InvokeResponseBody};
use tauri::{AppHandle, Manager, State};

pub(crate) async fn blocking<T, F>(job: F) -> Result<T, String>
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

/// The installed agy version and the newest one; the core's proxy setting applies to the lookup.
#[tauri::command]
pub async fn agy_version() -> Result<Value, String> {
    blocking(|| core::run_json(&["agy-version"])).await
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
pub async fn conversations() -> Result<Value, String> {
    blocking(|| core::run_json(&["conversations"])).await
}

#[tauri::command]
pub async fn conversation_model(id: String) -> Result<Value, String> {
    blocking(move || core::run_json(&["conversation-model", &id])).await
}

/// The usage report of every period at once, so the window can switch between them without
/// asking again and all of them come from one reading.
#[tauri::command]
pub async fn usage_report() -> Result<Value, String> {
    blocking(|| core::run_json(&["stats", "--all-periods"])).await
}

/// Runs a core command whose arguments were put together here.
fn run_core(args: &[String]) -> Result<Value, String> {
    let refs: Vec<&str> = args.iter().map(String::as_str).collect();
    core::run_json(&refs)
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
    blocking(move || run_core(&group_args(&email, &group))).await
}

fn weight_args(email: &str, weight: i64) -> Vec<String> {
    vec!["weight".to_string(), email.to_string(), weight.to_string()]
}

/// After `--`, so that a name that starts with a dash is still taken as the name (the core then
/// says whether it accepts it); an empty one takes the alias away.
fn alias_args(email: &str, alias: &str) -> Vec<String> {
    vec![
        "alias".to_string(),
        email.to_string(),
        "--".to_string(),
        alias.to_string(),
    ]
}

#[tauri::command]
pub async fn set_weight(email: String, weight: i64) -> Result<Value, String> {
    blocking(move || run_core(&weight_args(&email, weight))).await
}

#[tauri::command]
pub async fn set_alias(email: String, alias: String) -> Result<Value, String> {
    blocking(move || run_core(&alias_args(&email, &alias))).await
}

/// `--field=value` keeps every value, even one that starts with a dash, as that field's value;
/// empty fields clear them, and all of them empty remove the account's subscription details.
fn subscription_args(
    email: &str,
    plan: &str,
    price: &str,
    period: &str,
    next_payment: &str,
    payment_card: &str,
) -> Vec<String> {
    vec![
        "subscription".to_string(),
        email.to_string(),
        format!("--plan={plan}"),
        format!("--price={price}"),
        format!("--period={period}"),
        format!("--next-payment={next_payment}"),
        format!("--payment-card={payment_card}"),
    ]
}

#[tauri::command]
pub async fn set_subscription(
    email: String,
    plan: String,
    price: String,
    period: String,
    next_payment: String,
    payment_card: String,
) -> Result<Value, String> {
    blocking(move || {
        run_core(&subscription_args(
            &email,
            &plan,
            &price,
            &period,
            &next_payment,
            &payment_card,
        ))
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
    blocking(move || run_core(&app_auto_group_args(&group))).await
}

#[tauri::command]
pub async fn default_directory() -> Result<String, String> {
    blocking(|| Ok(shell_env::home())).await
}

#[tauri::command]
pub async fn start_refresh(
    app: AppHandle,
    force: bool,
    email: Option<String>,
) -> Result<(), String> {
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
            .start(&app, Kind::Refresh, &arg_refs)
            .map(|_| ())
    })
    .await
}

#[tauri::command]
pub async fn start_add_account(app: AppHandle) -> Result<(), String> {
    blocking(move || {
        match app
            .state::<Streams>()
            .start(&app, Kind::AddAccount, &["add-account"])?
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
pub async fn start_app_auto(app: AppHandle) -> Result<(), String> {
    blocking(move || {
        app.state::<Streams>()
            .start(&app, Kind::AppAuto, &["app-auto"])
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

/// Stops a live session, then removes its conversation data from disk through the core.
#[tauri::command]
pub async fn delete_session(
    app: AppHandle,
    session_id: String,
    conversation_id: String,
) -> Result<(), String> {
    app.state::<Sessions>().close(&session_id);
    if conversation_id.is_empty() {
        return Ok(());
    }
    blocking(move || {
        core::run_json(&["delete-conversation", &conversation_id]).map(|_| ())
    })
    .await
}

#[tauri::command]
pub fn running_sessions(sessions: State<'_, Sessions>) -> usize {
    sessions.running()
}

/// The ids of the sessions the backend still runs, so a reloaded window can restore them.
#[tauri::command]
pub fn live_session_ids(sessions: State<'_, Sessions>) -> Vec<String> {
    sessions.live_ids()
}

/// Reconnects the window to a live session's output and reports its current status.
#[tauri::command]
pub fn attach_session(
    sessions: State<'_, Sessions>,
    id: String,
    on_data: Channel<InvokeResponseBody>,
) -> Result<Option<Attached>, String> {
    sessions.attach(&id, on_data)
}

/// Asks a live session to move to another account in place.
#[tauri::command]
pub fn swap_session(sessions: State<'_, Sessions>, id: String, account: String) -> Result<(), String> {
    sessions.swap(&id, &account)
}

#[tauri::command]
pub fn quit_app(app: AppHandle) {
    app.exit(0);
}

#[tauri::command]
pub fn request_quit(app: AppHandle) {
    crate::tray::request_quit(&app);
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
pub async fn check_update() -> Result<Option<UpdateInfo>, String> {
    blocking(|| updater::check(&proxy::online_env())).await
}

#[tauri::command]
pub async fn prepare_update(app: AppHandle, info: UpdateInfo) -> Result<String, String> {
    blocking(move || app.state::<Updater>().prepare(info, &proxy::online_env())).await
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

    #[test]
    fn a_weight_goes_to_the_core_as_the_number_it_is() {
        assert_eq!(weight_args("a@x.com", 70), ["weight", "a@x.com", "70"]);
        assert_eq!(weight_args("a@x.com", -3), ["weight", "a@x.com", "-3"]);
    }

    #[test]
    fn subscription_fields_are_one_argument_each_whatever_they_start_with() {
        assert_eq!(
            subscription_args("a@x.com", "Pro", "¥720", "month", "2027-01-08", "-card"),
            [
                "subscription",
                "a@x.com",
                "--plan=Pro",
                "--price=¥720",
                "--period=month",
                "--next-payment=2027-01-08",
                "--payment-card=-card",
            ]
        );
        assert_eq!(
            subscription_args("a@x.com", "", "", "", "", ""),
            [
                "subscription",
                "a@x.com",
                "--plan=",
                "--price=",
                "--period=",
                "--next-payment=",
                "--payment-card=",
            ]
        );
    }

    #[test]
    fn an_alias_is_the_value_after_the_separator_whatever_it_starts_with() {
        assert_eq!(
            alias_args("a@x.com", "work"),
            ["alias", "a@x.com", "--", "work"]
        );
        assert_eq!(
            alias_args("a@x.com", "-x"),
            ["alias", "a@x.com", "--", "-x"]
        );
        assert_eq!(alias_args("a@x.com", ""), ["alias", "a@x.com", "--", ""]);
    }
}
