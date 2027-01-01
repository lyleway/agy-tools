// Tells the window when the core's quota cache changed (live quota, probes, or a quota error).
//
// [INPUT]
// - platform::quota_cache_path (POS: 跨平台原生原语层)
// - shell_env::get (POS: 登录 shell 环境)
// [OUTPUT]
// - spawn: 启动后台监听线程，额度缓存变化时向前端发 `quota-changed` 事件
// [POS] 额度缓存监听。轮询额度缓存文件的修改时间和大小，变化时通知窗口重读账号快照，
//       避免实时额度只写进后端缓存而界面长期滞后。

use crate::{platform, shell_env};
use serde_json::Value;
use std::fs;
use std::path::Path;
use std::thread;
use std::time::{Duration, SystemTime};
use tauri::{AppHandle, Emitter};

const POLL_INTERVAL: Duration = Duration::from_secs(1);

fn stamp(path: &Path) -> Option<(SystemTime, u64)> {
    let meta = fs::metadata(path).ok()?;
    Some((meta.modified().ok()?, meta.len()))
}

/// Starts the quota-cache watcher thread for the life of the app.
pub fn spawn(app: AppHandle) {
    thread::spawn(move || {
        let path = platform::quota_cache_path(shell_env::get());
        let mut seen = stamp(&path);
        loop {
            thread::sleep(POLL_INTERVAL);
            let current = stamp(&path);
            if current == seen {
                continue;
            }
            seen = current;
            if current.is_some() {
                let _ = app.emit("quota-changed", Value::Null);
            }
        }
    });
}
