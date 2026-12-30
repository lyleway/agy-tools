//! The macOS menu bar tray icon and rich popover window.

// [INPUT] 无项目内依赖
// [OUTPUT]
// - TRAY_WINDOW_LABEL: 悬浮窗的窗口标签
// - TraySummary: 前端传入的托盘摘要结构
// - build: 初始化系统托盘图标、右键菜单与悬浮窗
// - update: 更新托盘图标的提示文字（悬浮窗在打开时自行同步）
// - handle_window_event: 处理悬浮窗失焦自动隐藏与关闭拦截
// - show_main_window: 唤起主窗口（还原最小化、显示并聚焦）
// - request_quit: 收起悬浮窗，唤起主窗口并让它执行统一的退出确认流程
// [POS] 状态栏托盘。左键点击图标弹出精美的账号额度悬浮卡片，右键提供快捷菜单。

use serde::Deserialize;
use tauri::image::Image;
use tauri::menu::{Menu, MenuBuilder, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIcon, TrayIconBuilder, TrayIconEvent};
use tauri::{
    AppHandle, Emitter, Manager, PhysicalPosition, Position, Runtime, WebviewUrl,
    WebviewWindowBuilder, Window, WindowEvent,
};

const TRAY_ID: &str = "main";
pub const TRAY_WINDOW_LABEL: &str = "tray";
const POPOVER_WIDTH: f64 = 368.0;
const POPOVER_HEIGHT: f64 = 480.0;
const TRAY_ICON_BYTES: &[u8] = include_bytes!("../icons/tray.png");

#[derive(Debug, Clone, Deserialize)]
pub struct TraySummary {
    pub slot_label: String,
}

pub fn show_main_window<R: Runtime>(app: &AppHandle<R>) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

/// The main window owns the quit confirmation and auto-resume choice, so tray entry points
/// bring it forward and hand the request over instead of quitting directly.
pub fn request_quit<R: Runtime>(app: &AppHandle<R>) {
    if let Some(window) = app.get_webview_window(TRAY_WINDOW_LABEL) {
        let _ = window.hide();
    }
    show_main_window(app);
    let _ = app.emit("menu", "quit");
}

fn ensure_tray_window<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<tauri::WebviewWindow<R>> {
    if let Some(window) = app.get_webview_window(TRAY_WINDOW_LABEL) {
        return Ok(window);
    }
    WebviewWindowBuilder::new(
        app,
        TRAY_WINDOW_LABEL,
        WebviewUrl::App("index.html?view=tray".into()),
    )
    .title("Agy 管家状态")
    .inner_size(POPOVER_WIDTH, POPOVER_HEIGHT)
    .resizable(false)
    .decorations(false)
    .transparent(true)
    .shadow(true)
    .always_on_top(true)
    .skip_taskbar(true)
    .visible(false)
    .build()
}

fn position_under_tray<R: Runtime>(window: &tauri::WebviewWindow<R>, rect: &tauri::Rect) {
    let scale = window.scale_factor().unwrap_or(2.0);
    let icon_pos = rect.position.to_physical::<f64>(scale);
    let icon_size = rect.size.to_physical::<f64>(scale);
    let win_w = POPOVER_WIDTH * scale;
    let win_h = POPOVER_HEIGHT * scale;
    let margin = (6.0 * scale).round() as i32;

    let mut x = (icon_pos.x + icon_size.width / 2.0 - win_w / 2.0).round() as i32;
    let mut y = (icon_pos.y + icon_size.height).round() as i32 + margin;

    if let Ok(Some(monitor)) = window.current_monitor() {
        let m_pos = monitor.position();
        let m_size = monitor.size();
        let max_x = m_pos.x + m_size.width as i32 - win_w.round() as i32 - margin;
        let min_x = m_pos.x + margin;
        if max_x >= min_x {
            x = x.clamp(min_x, max_x);
        }
        // Bottom taskbars (standard on Windows) need the popover above the tray icon.
        let midpoint_y = m_pos.y as f64 + m_size.height as f64 / 2.0;
        if icon_pos.y + icon_size.height / 2.0 > midpoint_y {
            let above = (icon_pos.y - win_h).round() as i32 - margin;
            let min_y = m_pos.y + margin;
            let max_y = m_pos.y + m_size.height as i32 - win_h.round() as i32 - margin;
            y = if max_y >= min_y {
                above.clamp(min_y, max_y)
            } else {
                above.max(min_y)
            };
        }
    }
    let _ = window.set_position(Position::Physical(PhysicalPosition::new(x, y)));
}

fn toggle_popover<R: Runtime>(app: &AppHandle<R>, rect: &tauri::Rect) {
    let Ok(window) = ensure_tray_window(app) else {
        return;
    };
    if window.is_visible().unwrap_or(false) {
        let _ = window.hide();
        return;
    }
    position_under_tray(&window, rect);
    let _ = window.show();
    let _ = window.set_focus();
    let _ = app.emit_to(TRAY_WINDOW_LABEL, "tray-sync", ());
}

fn build_context_menu<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<Menu<R>> {
    let show = MenuItem::with_id(app, "tray-show", "打开主窗口", true, None::<&str>)?;
    let refresh = MenuItem::with_id(app, "tray-refresh", "刷新额度", true, None::<&str>)?;
    let accounts = MenuItem::with_id(app, "tray-accounts", "账号管理…", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "tray-quit", "退出 Agy 管家", true, None::<&str>)?;

    MenuBuilder::new(app)
        .item(&show)
        .item(&refresh)
        .item(&accounts)
        .separator()
        .item(&quit)
        .build()
}

pub fn build<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<TrayIcon<R>> {
    let icon = Image::from_bytes(TRAY_ICON_BYTES)?;
    let menu = build_context_menu(app)?;
    let _ = ensure_tray_window(app);

    TrayIconBuilder::with_id(TRAY_ID)
        .icon(icon)
        .icon_as_template(cfg!(target_os = "macos"))
        .tooltip("Agy 管家")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                rect,
                ..
            } = event
            {
                toggle_popover(tray.app_handle(), &rect);
            }
        })
        .on_menu_event(|app, event| match event.id().as_ref() {
            "tray-show" => {
                show_main_window(app);
            }
            "tray-refresh" => {
                let _ = app.emit("menu", "refresh-quota");
            }
            "tray-accounts" => {
                show_main_window(app);
                let _ = app.emit("menu", "accounts");
            }
            "tray-quit" => {
                request_quit(app);
            }
            _ => {}
        })
        .build(app)
}

/// Sets the tray icon's tooltip.
///
/// The popover is not told: `toggle_popover` resyncs it when it opens, and it is itself a caller
/// of this function, so a notice here would make each reload of the popover start the next.
pub fn update<R: Runtime>(app: &AppHandle<R>, summary: &TraySummary) {
    if let Some(tray) = app.tray_by_id(TRAY_ID) {
        let _ = tray.set_tooltip(Some(&summary.slot_label));
    }
}

/// Keeps the tray popover ephemeral: blur or close hides it rather than destroying or quitting.
pub fn handle_window_event<R: Runtime>(window: &Window<R>, event: &WindowEvent) -> bool {
    if window.label() != TRAY_WINDOW_LABEL {
        return false;
    }
    match event {
        WindowEvent::Focused(false) => {
            let _ = window.hide();
        }
        WindowEvent::CloseRequested { api, .. } => {
            api.prevent_close();
            let _ = window.hide();
        }
        _ => {}
    }
    true
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::Arc;
    use tauri::test::{mock_builder, mock_context, noop_assets};
    use tauri::Listener;

    #[test]
    fn request_quit_asks_the_main_window_to_run_the_shared_confirmation() {
        let app = mock_builder()
            .build(mock_context(noop_assets()))
            .expect("mock app");
        let heard = Arc::new(AtomicUsize::new(0));
        let counter = Arc::clone(&heard);
        app.listen_any("menu", move |event| {
            if event.payload() == "\"quit\"" {
                counter.fetch_add(1, Ordering::SeqCst);
            }
        });

        request_quit(app.handle());

        assert_eq!(heard.load(Ordering::SeqCst), 1);
    }

    /// The popover pushes summaries too, so telling it about each push makes every reload of
    /// the popover start the next one.
    #[test]
    fn updating_the_tray_does_not_tell_the_popover() {
        let app = mock_builder()
            .build(mock_context(noop_assets()))
            .expect("mock app");
        let told = Arc::new(AtomicUsize::new(0));
        let counter = Arc::clone(&told);
        app.listen_any("tray-sync", move |_| {
            counter.fetch_add(1, Ordering::SeqCst);
        });

        update(
            app.handle(),
            &TraySummary {
                slot_label: "alice".into(),
            },
        );
        assert_eq!(told.load(Ordering::SeqCst), 0);

        // The listener hears a real notice, so the zero above is not an unwired listener.
        app.emit_to(TRAY_WINDOW_LABEL, "tray-sync", ())
            .expect("emit");
        assert_eq!(told.load(Ordering::SeqCst), 1);
    }
}
