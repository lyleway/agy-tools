// [INPUT]
// - (external) arboard — 系统剪贴板的跨平台读写
// - (external) serde / serde_json — 命令返回值序列化
// [OUTPUT]
// - ClipboardContent: 系统剪贴板当前内容（文本、复制文件、图片/视频或空）
// - clipboard_read: 读取系统剪贴板，优先复制文件、其次文本、最后图片
// - clipboard_write: 把文本写入系统剪贴板（供 OSC 52 复制使用）
// [POS] 剪贴板命令。让终端右键粘贴、拖放与 OSC 52 读写复用系统剪贴板；图片/视频只报告类别，
//       由 agy 自己读取，避免在壳层重复复制大块数据。

use arboard::Clipboard;
use serde::Serialize;

#[derive(Debug, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "camelCase")]
pub enum ClipboardContent {
    Text { text: String },
    Files { paths: Vec<String> },
    Media,
    Empty,
}

fn read_content(mut clipboard: Clipboard) -> ClipboardContent {
    if let Ok(paths) = clipboard.get().file_list() {
        let paths: Vec<String> = paths
            .into_iter()
            .filter_map(|path| path.to_str().map(ToOwned::to_owned))
            .collect();
        if !paths.is_empty() {
            return ClipboardContent::Files { paths };
        }
    }
    if let Ok(text) = clipboard.get_text() {
        if !text.is_empty() {
            return ClipboardContent::Text { text };
        }
    }
    if clipboard.get_image().is_ok() {
        return ClipboardContent::Media;
    }
    ClipboardContent::Empty
}

#[tauri::command]
pub fn clipboard_read() -> Result<ClipboardContent, String> {
    let clipboard = Clipboard::new().map_err(|_| "没能读取系统剪贴板".to_string())?;
    Ok(read_content(clipboard))
}

#[tauri::command]
pub fn clipboard_write(text: String) -> Result<(), String> {
    let mut clipboard = Clipboard::new().map_err(|_| "没能写入系统剪贴板".to_string())?;
    clipboard
        .set_text(text)
        .map_err(|_| "没能写入系统剪贴板".to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clipboard_content_serializes_to_the_frontend_shape() {
        assert_eq!(
            serde_json::to_value(ClipboardContent::Text {
                text: "hello".to_string()
            })
            .unwrap(),
            serde_json::json!({ "kind": "text", "text": "hello" })
        );
        assert_eq!(
            serde_json::to_value(ClipboardContent::Files {
                paths: vec!["/tmp/a.png".to_string()]
            })
            .unwrap(),
            serde_json::json!({ "kind": "files", "paths": ["/tmp/a.png"] })
        );
        assert_eq!(
            serde_json::to_value(ClipboardContent::Media).unwrap(),
            serde_json::json!({ "kind": "media" })
        );
        assert_eq!(
            serde_json::to_value(ClipboardContent::Empty).unwrap(),
            serde_json::json!({ "kind": "empty" })
        );
    }
}
