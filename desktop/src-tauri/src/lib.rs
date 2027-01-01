// [INPUT]
// - commands (POS: 窗口命令)
// - commands_clipboard (POS: 剪贴板命令)
// - commands_proxy (POS: 网络代理的窗口命令)
// - commands_terminal (POS: 终端相关的窗口命令)
// - core (POS: Python 核心调用)
// - menu::build (POS: 原生菜单栏)
// - platform (POS: 跨平台原生原语层)
// - proc (POS: 带期限的子进程)
// - pty (POS: 伪终端子进程)
// - quota_watch::spawn (POS: 额度缓存监听)
// - release (POS: 发布元数据解析)
// - sessions::Sessions (POS: 终端会话管理)
// - shell_env::get (POS: 登录 shell 环境)
// - status::directory, remove_stale (POS: 会话状态文件)
// - stream::Streams (POS: 流式核心命令)
// - tray::build, handle_window_event (POS: 状态栏托盘)
// - updater::Updater (POS: 应用内更新器)
// - updater_ops (POS: 应用内更新平台后端)
// [OUTPUT]
// - run: 启动 Tauri 应用
// [POS] 应用装配。注册插件、窗口/终端/剪贴板命令与菜单；还有会话在运行时，关窗或退出先请窗口确认；
//       退出时收尾会话与流式任务，启动时清理过期的状态文件并监听额度缓存变化。

mod commands;
mod commands_clipboard;
mod commands_proxy;
mod commands_terminal;
mod core;
mod menu;
mod platform;
mod proc;
mod proxy;
mod pty;
mod quota_watch;
mod release;
mod sessions;
mod shell_env;
mod status;
mod stream;
mod tray;
mod updater;
mod updater_ops;

use sessions::Sessions;
use stream::Streams;
use tauri::{Emitter, Manager, RunEvent, WindowEvent};
use updater::Updater;

/// Asks the window to confirm before sessions that are still running are ended.
fn ask_before_closing(app: &tauri::AppHandle) {
    let _ = app.emit("close-requested", ());
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .manage(Sessions::default())
        .manage(Streams::default())
        .manage(Updater::default())
        .menu(menu::build)
        .on_menu_event(|app, event| {
            let _ = app.emit("menu", event.id().as_ref());
        })
        .on_window_event(|window, event| {
            if tray::handle_window_event(window, event) {
                return;
            }
            if let WindowEvent::CloseRequested { api, .. } = event {
                let app = window.app_handle();
                if app.state::<Sessions>().running() > 0 {
                    api.prevent_close();
                    ask_before_closing(app);
                }
            }
        })
        .setup(|app| {
            tray::build(app.handle())?;
            quota_watch::spawn(app.handle().clone());
            // Resolving the login-shell environment takes a moment; do it before it is needed.
            std::thread::spawn(|| {
                status::remove_stale(&status::directory(shell_env::get()));
            });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::health,
            commands::agy_version,
            commands::install_hook,
            commands::accounts,
            commands::conversations,
            commands::conversation_model,
            commands::usage_report,
            commands::set_rotation_group,
            commands::set_weight,
            commands::set_alias,
            commands::set_subscription,
            commands::remove_account,
            commands::switch_app,
            commands::set_app_auto_group,
            commands::default_directory,
            commands::start_refresh,
            commands::start_add_account,
            commands::submit_auth_code,
            commands::cancel_add_account,
            commands::start_app_auto,
            commands::stop_app_auto,
            commands::create_session,
            commands::write_session,
            commands::resize_session,
            commands::close_session,
            commands::delete_session,
            commands::running_sessions,
            commands::live_session_ids,
            commands::attach_session,
            commands::swap_session,
            commands::quit_app,
            commands::request_quit,
            commands::update_tray,
            commands::show_main,
            commands::check_update,
            commands::prepare_update,
            commands::apply_update,
            commands_terminal::terminal_status,
            commands_terminal::terminal_install,
            commands_terminal::terminal_uninstall,
            commands_terminal::display_settings,
            commands_terminal::set_display,
            commands_terminal::compaction_settings,
            commands_terminal::set_compaction,
            commands_terminal::migration_preview,
            commands_terminal::migration_apply,
            commands_terminal::migration_rollback,
            commands_proxy::proxy_status,
            commands_proxy::proxy_set,
            commands_proxy::proxy_bypass,
            commands_clipboard::clipboard_read,
            commands_clipboard::clipboard_write,
        ])
        .build(tauri::generate_context!())
        .expect("failed to build the app")
        .run(|app, event| match event {
            // Quitting from the Dock or the menu: no window is closing, so ask here.
            RunEvent::ExitRequested {
                api, code: None, ..
            } => {
                if app.state::<Sessions>().running() > 0 {
                    api.prevent_exit();
                    ask_before_closing(app);
                }
            }
            RunEvent::Exit => {
                app.state::<Sessions>().shutdown();
                app.state::<Streams>().shutdown();
                app.state::<Updater>().cleanup();
            }
            _ => {}
        });
}
