//! The status file each session's core process keeps up to date.

// [INPUT]
// - platform::EnvMap, status_dir (POS: 跨平台原生原语层)
// [OUTPUT]
// - Watch: 每次变化只报告一次，读到还不完整的文件时稍后重试
// - directory / path_for: 状态文件位置
// - remove_stale: 清理过期文件
// [POS] 会话状态文件。每个会话的核心进程维护一个状态文件；这里定位它、发现其变化，
//       并清理过期的文件。

use crate::platform::{self, EnvMap};
use serde_json::Value;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime};

const STALE_AFTER: Duration = Duration::from_secs(24 * 3600);

pub fn directory(env: &EnvMap) -> PathBuf {
    platform::status_dir(env)
}

pub fn path_for(env: &EnvMap, session_id: &str) -> PathBuf {
    directory(env).join(format!("session-{session_id}.json"))
}

/// Reports a status file's content once per change.
pub struct Watch {
    path: PathBuf,
    seen: Option<(SystemTime, u64)>,
}

impl Watch {
    pub fn new(path: PathBuf) -> Self {
        Self { path, seen: None }
    }

    pub fn changed(&mut self) -> Option<Value> {
        let meta = fs::metadata(&self.path).ok()?;
        let stamp = (meta.modified().ok()?, meta.len());
        if self.seen == Some(stamp) {
            return None;
        }
        // A half-written file is retried on the next poll: it was not recorded as seen.
        let value = serde_json::from_slice(&fs::read(&self.path).ok()?).ok()?;
        self.seen = Some(stamp);
        Some(value)
    }

    pub fn remove(&self) {
        let _ = fs::remove_file(&self.path);
    }
}

/// Deletes status files left behind by sessions of earlier runs.
pub fn remove_stale(directory: &Path) {
    let Ok(entries) = fs::read_dir(directory) else {
        return;
    };
    for entry in entries.flatten() {
        let old = entry
            .metadata()
            .and_then(|meta| meta.modified())
            .ok()
            .and_then(|modified| modified.elapsed().ok())
            .is_some_and(|age| age > STALE_AFTER);
        if old {
            let _ = fs::remove_file(entry.path());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::time::Instant;

    fn scratch(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("agy-status-{name}-{}", std::process::id()));
        fs::create_dir_all(&dir).expect("creates scratch dir");
        dir
    }

    #[test]
    fn reports_each_change_once() {
        let dir = scratch("watch");
        let file = dir.join("s.json");
        let mut watch = Watch::new(file.clone());
        assert_eq!(watch.changed(), None, "no file yet");

        fs::write(&file, r#"{"state": "starting"}"#).unwrap();
        assert_eq!(watch.changed(), Some(json!({"state": "starting"})));
        assert_eq!(watch.changed(), None, "unchanged");

        let started = Instant::now();
        loop {
            fs::write(&file, r#"{"state": "running", "x": 1}"#).unwrap();
            if let Some(value) = watch.changed() {
                assert_eq!(value["state"], "running");
                break;
            }
            assert!(started.elapsed() < Duration::from_secs(2));
        }
        watch.remove();
        assert_eq!(watch.changed(), None);
        let _ = fs::remove_dir_all(dir);
    }

    #[test]
    fn retries_a_file_that_is_not_valid_yet() {
        let dir = scratch("partial");
        let file = dir.join("s.json");
        let mut watch = Watch::new(file.clone());
        fs::write(&file, r#"{"state": "ru"#).unwrap();
        assert_eq!(watch.changed(), None);
        fs::write(&file, r#"{"state": "running", "pad": "xxxxxxxx"}"#).unwrap();
        assert_eq!(
            watch.changed().map(|value| value["state"].clone()),
            Some(json!("running"))
        );
        let _ = fs::remove_dir_all(dir);
    }

    #[test]
    fn leaves_recent_files_alone() {
        let dir = scratch("stale");
        let file = dir.join("session-x.json");
        fs::write(&file, "{}").unwrap();
        remove_stale(&dir);
        assert!(file.exists());
        let _ = fs::remove_dir_all(dir);
    }
}
