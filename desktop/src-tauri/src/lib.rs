// [INPUT]
// - acp_sessions::Sessions (POS: ACP 会话管理)
// - commands (POS: 窗口命令)
// - core (POS: Python 核心调用)
// - menu::build (POS: 原生菜单栏)
// - proc (POS: 带期限的子进程)
// - proxy::AppProxy (POS: 网络代理支持)
// - shell_env::home (POS: 登录 shell 环境)
// - stream::Streams (POS: 流式核心命令)
// - updater::Updater (POS: 应用内更新器)
// [OUTPUT]
// - run: 启动 Tauri 应用
// [POS] 应用装配。注册插件、ACP 会话与命令、原生菜单与拖拽转发；还有会话在运行时，
//       关窗或退出先请窗口确认，退出时优雅关闭所有子进程。

mod acp_sessions;
mod commands;
mod core;
mod menu;
mod platform;
mod proc;
mod proxy;
mod release;
mod shell_env;
mod stream;
mod tray;
mod updater;
mod updater_ops;

use acp_sessions::Sessions;
use proxy::AppProxy;
use serde_json::json;
use stream::Streams;
use tauri::{DragDropEvent, Emitter, Manager, RunEvent, WindowEvent};
use updater::Updater;

/// Asks the window to confirm before sessions that are still running are ended.
fn ask_before_closing(app: &tauri::AppHandle) {
    let _ = app.emit("close-requested", ());
}

fn emit_file_drag(window: &tauri::Window, drag_event: &DragDropEvent) {
    let payload = match drag_event {
        DragDropEvent::Enter { paths, .. } => json!({ "kind": "enter", "paths": paths }),
        DragDropEvent::Over { .. } => json!({ "kind": "over" }),
        DragDropEvent::Leave => json!({ "kind": "leave" }),
        DragDropEvent::Drop { paths, .. } => json!({ "kind": "drop", "paths": paths }),
        _ => return,
    };
    let _ = window.app_handle().emit("file-drag", payload);
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .manage(AppProxy::default())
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
            match event {
                WindowEvent::DragDrop(drag_event) => emit_file_drag(window, drag_event),
                WindowEvent::CloseRequested { api, .. } => {
                    let app = window.app_handle();
                    if app.state::<Sessions>().running() > 0 {
                        api.prevent_close();
                        ask_before_closing(app);
                    }
                }
                _ => {}
            }
        })
        .setup(|app| {
            tray::build(app.handle())?;
            // Resolve login-shell env once off the UI thread before the first session starts.
            std::thread::spawn(|| {
                let _ = shell_env::get();
            });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::health,
            commands::install_hook,
            commands::accounts,
            commands::conversations,
            commands::set_rotation,
            commands::remove_account,
            commands::default_directory,
            commands::set_default_proxy,
            commands::start_refresh,
            commands::start_add_account,
            commands::submit_auth_code,
            commands::cancel_add_account,
            commands::create_session,
            commands::send_acp_command,
            commands::close_session,
            commands::running_sessions,
            commands::notify_desktop,
            commands::read_image_preview,
            commands::quit_app,
            commands::request_quit,
            commands::update_tray,
            commands::show_main,
            commands::check_update,
            commands::prepare_update,
            commands::apply_update,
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
