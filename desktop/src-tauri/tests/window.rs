//! The main window's settings, checked as data.
//!
//! Signing in sends the user to their browser, so the window is inactive when they come back.
//! macOS then spends the first click on activating the window and never passes it to the page,
//! which makes the first press of a button look like it did nothing.

use serde_json::Value;
use std::path::Path;

fn main_window() -> Value {
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("tauri.macos.conf.json");
    let text = std::fs::read_to_string(path).expect("config file is readable");
    let config: Value = serde_json::from_str(&text).expect("config file is valid JSON");
    config["app"]["windows"]
        .as_array()
        .and_then(|windows| windows.iter().find(|window| window["label"] == "main"))
        .expect("a window labelled main")
        .clone()
}

#[test]
fn the_first_click_on_an_inactive_window_reaches_the_page() {
    assert_eq!(main_window()["acceptFirstMouse"], Value::Bool(true));
}

#[test]
fn dropped_files_reach_the_window() {
    let base = Path::new(env!("CARGO_MANIFEST_DIR")).join("tauri.conf.json");
    let base: Value = serde_json::from_str(
        &std::fs::read_to_string(base).expect("base config is readable"),
    )
    .expect("base config is valid JSON");
    let base_window = base["app"]["windows"]
        .as_array()
        .and_then(|windows| windows.iter().find(|window| window["label"] == "main"))
        .expect("a window labelled main");
    assert_eq!(main_window()["dragDropEnabled"], Value::Bool(true));
    assert_eq!(base_window["dragDropEnabled"], Value::Bool(true));
}
