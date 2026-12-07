//! Platform-specific update target resolution, payload staging, and apply command builders.

// [INPUT]
// - platform::detach_background (POS: 跨平台原生原语层)
// - proc::run (POS: 带期限的子进程)
// [OUTPUT]
// - current_install_target / bundle_from_exe: 定位当前安装目标（macOS 的 .app 包、Windows 的可执行文件）
// - verify_sha256 / finalize_download: 校验 SHA-256；下载并校验安装包，落成可应用的更新（解包后的 .app
//   或格式正确的安装器）
// - build_apply_command: 构造在应用退出后替换安装并按需重新启动的命令
// [POS] 应用内更新平台后端。负责定位当前安装目标、校验 SHA-256、解包或校验安装器与构造应用替换命令。

use crate::{platform, proc};
use sha2::{Digest, Sha256};
#[cfg(not(windows))]
use std::ffi::OsStr;
use std::fs::{self, File};
use std::io;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

#[cfg(not(windows))]
const APP_BUNDLE_NAME: &str = "Agy 管家.app";
#[cfg(not(windows))]
const TOOL_TIMEOUT: std::time::Duration = std::time::Duration::from_secs(30);

#[cfg(not(windows))]
const APPLY_SCRIPT: &str = r#"
OLD_PID="$1"
STAGED_APP="$2"
TARGET_APP="$3"
STAGE_DIR="$4"
RELAUNCH="$5"
BACKUP_APP="${TARGET_APP}.updating-bak"

i=0
while kill -0 "$OLD_PID" 2>/dev/null && [ "$i" -lt 80 ]; do
  sleep 0.1
  i=$((i + 1))
done

rm -rf "$BACKUP_APP"
if [ -e "$TARGET_APP" ]; then
  mv "$TARGET_APP" "$BACKUP_APP" || exit 1
fi
if ditto "$STAGED_APP" "$TARGET_APP"; then
  xattr -cr "$TARGET_APP" >/dev/null 2>&1 || true
  rm -rf "$BACKUP_APP" "$STAGE_DIR"
  if [ "$RELAUNCH" = "1" ]; then
    sleep 0.2
    open "$TARGET_APP" >/dev/null 2>&1 || true
  fi
else
  rm -rf "$TARGET_APP"
  if [ -e "$BACKUP_APP" ]; then
    mv "$BACKUP_APP" "$TARGET_APP" || true
  fi
  rm -rf "$STAGE_DIR"
  exit 1
fi
"#;

pub fn bundle_from_exe(exe: &Path) -> Result<PathBuf, String> {
    #[cfg(windows)]
    {
        if exe.is_file() {
            return Ok(exe.to_path_buf());
        }
        Err("仅支持已安装的桌面版应用内更新，开发模式请从源码重新构建".to_string())
    }
    #[cfg(not(windows))]
    {
        let bundle = exe
            .parent()
            .and_then(Path::parent)
            .and_then(Path::parent)
            .ok_or_else(|| "仅支持已安装的桌面版应用内更新，请使用新版安装包".to_string())?;
        if bundle.extension() != Some(OsStr::new("app"))
            || !bundle.join("Contents/MacOS/agy-manager").is_file()
        {
            return Err("仅支持已安装的桌面版应用内更新，开发模式请从源码重新构建".to_string());
        }
        Ok(bundle.to_path_buf())
    }
}

pub fn current_install_target() -> Result<PathBuf, String> {
    let exe = std::env::current_exe().map_err(|_| "无法定位当前应用程序路径".to_string())?;
    bundle_from_exe(&exe)
}

pub fn verify_sha256(file: &Path, expected: &str) -> Result<(), String> {
    let mut reader = File::open(file)
        .map_err(|_| "无法校验安装包完整性，请重试或前往下载页手动安装".to_string())?;
    let mut hasher = Sha256::new();
    io::copy(&mut reader, &mut hasher)
        .map_err(|_| "无法校验安装包完整性，请重试或前往下载页手动安装".to_string())?;
    let actual: String = hasher
        .finalize()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    if !actual.eq_ignore_ascii_case(expected) {
        return Err("安装包校验未通过，请重试或前往下载页手动安装".to_string());
    }
    Ok(())
}

#[cfg(not(windows))]
pub fn finalize_download(
    stage_dir: &Path,
    expected_sha256: Option<&str>,
    download_fn: impl FnOnce(&Path) -> Result<(), String>,
) -> Result<PathBuf, String> {
    let archive_path = stage_dir.join("update.tar.gz");
    download_fn(&archive_path)?;
    if let Some(expected) = expected_sha256 {
        verify_sha256(&archive_path, expected)?;
    }
    let mut tar = Command::new("/usr/bin/tar");
    tar.arg("-xzf").arg(&archive_path).arg("-C").arg(stage_dir);
    let tar_out =
        proc::run(&mut tar, TOOL_TIMEOUT).map_err(|_| "解压安装包超时，请重试".to_string())?;
    if !tar_out.status.success() {
        return Err("解压安装包失败，请重试或前往下载页手动安装".to_string());
    }
    let _ = fs::remove_file(&archive_path);
    let app_dir = stage_dir.join(APP_BUNDLE_NAME);
    if !app_dir.join("Contents/MacOS/agy-manager").is_file()
        || !app_dir.join("Contents/Resources/core/bin/agy-core").is_file()
    {
        return Err("下载的安装包内容不完整，请重试或前往下载页手动安装".to_string());
    }
    Ok(app_dir)
}

#[cfg(windows)]
pub fn finalize_download(
    stage_dir: &Path,
    expected_sha256: Option<&str>,
    download_fn: impl FnOnce(&Path) -> Result<(), String>,
) -> Result<PathBuf, String> {
    let _ = proc::run;
    let setup_path = stage_dir.join("Agy-Manager-setup.exe");
    download_fn(&setup_path)?;
    if let Some(expected) = expected_sha256 {
        verify_sha256(&setup_path, expected)?;
    }
    let header = fs::read(&setup_path)
        .map(|b| b.get(..2).unwrap_or(&[]).to_vec())
        .unwrap_or_default();
    if header != b"MZ" {
        return Err("下载的安装包格式无效，请前往下载页手动安装".to_string());
    }
    Ok(setup_path)
}

#[cfg(not(windows))]
pub fn build_apply_command(
    old_pid: u32,
    staged_payload: &Path,
    target_path: &Path,
    stage_dir: &Path,
    relaunch: bool,
) -> Command {
    let mut cmd = Command::new("/bin/sh");
    cmd.arg("-c")
        .arg(APPLY_SCRIPT)
        .arg("agy-updater")
        .arg(old_pid.to_string())
        .arg(staged_payload)
        .arg(target_path)
        .arg(stage_dir)
        .arg(if relaunch { "1" } else { "0" })
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    platform::detach_background(&mut cmd);
    cmd
}

#[cfg(windows)]
pub fn build_apply_command(
    old_pid: u32,
    staged_payload: &Path,
    target_path: &Path,
    stage_dir: &Path,
    relaunch: bool,
) -> Command {
    let relaunch_part = if relaunch {
        format!(" && start \"\" \"{}\"", target_path.display())
    } else {
        String::new()
    };
    let script = format!(
        "for /L %i in (1,1,40) do @(tasklist /FI \"PID eq {old_pid}\" 2>NUL | find /I \"{old_pid}\" >NUL && timeout /T 1 /NOBREAK >NUL || goto :run)\r\n:run\r\n\"{}\" /S && rmdir /S /Q \"{}\"{relaunch_part}",
        staged_payload.display(),
        stage_dir.display(),
    );
    let mut cmd = Command::new("cmd.exe");
    cmd.args(["/d", "/c", &script])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    platform::detach_background(&mut cmd);
    cmd
}
