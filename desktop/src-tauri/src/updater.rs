//! Self-contained macOS & Windows in-app updater backed by GitHub Releases.

// [INPUT]
// - platform::curl_command (POS: 跨平台 curl 调用)
// - proc::run (POS: 带期限的子进程)
// - proxy::env_with_proxy (POS: 网络代理环境构造)
// - release::parse_release, UpdateInfo (POS: 发布元数据解析)
// - shell_env::get (POS: 登录或系统环境)
// - updater_ops (POS: 平台目标定位、SHA-256 校验与替换命令构造)
// [OUTPUT]
// - UpdateInfo / Updater: 更新检查、下载校验与重启安装器
// [POS] 应用内更新器。检查 GitHub Releases 新版本、下载并校验安装包，在用户确认重启后应用更新。

pub use crate::release::UpdateInfo;
use crate::{platform, proc, proxy, release, shell_env, updater_ops};
use std::fs::{self, OpenOptions};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::Mutex;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

const RELEASES_API_URL: &str = "https://api.github.com/repos/lyleway/agy-tools/releases/latest";
const CHECK_TIMEOUT: Duration = Duration::from_secs(12);
const DOWNLOAD_TIMEOUT: Duration = Duration::from_secs(180);

#[derive(Clone, Debug)]
struct StagedUpdate {
    version: String,
    stage_dir: PathBuf,
    payload_path: PathBuf,
}

#[derive(Default)]
pub struct Updater {
    staged: Mutex<Option<StagedUpdate>>,
    busy: Mutex<bool>,
}

struct BusyGuard<'a> {
    flag: &'a Mutex<bool>,
}

impl Drop for BusyGuard<'_> {
    fn drop(&mut self) {
        let mut guard = self.flag.lock().unwrap_or_else(|p| p.into_inner());
        *guard = false;
    }
}

struct StageDirGuard(Option<PathBuf>);

impl StageDirGuard {
    fn disarm(&mut self) {
        self.0 = None;
    }
}

impl Drop for StageDirGuard {
    fn drop(&mut self) {
        if let Some(dir) = self.0.take() {
            let _ = fs::remove_dir_all(dir);
        }
    }
}

fn ensure_writable_dir(dir: &Path) -> Result<(), String> {
    let probe = dir.join(format!(".agy-update-probe-{}", std::process::id()));
    OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&probe)
        .map_err(|_| "没有权限写入当前应用目录，请将应用放到可写目录后更新".to_string())?;
    let _ = fs::remove_file(probe);
    Ok(())
}

fn curl_command(proxy_url: &str) -> Result<Command, String> {
    let env = proxy::env_with_proxy(shell_env::get(), proxy_url)?;
    Ok(platform::curl_command(&env))
}

fn download_to(proxy_url: &str, url: &str, dest: &Path) -> Result<(), String> {
    let mut dl = curl_command(proxy_url)?;
    dl.args([
        "-fSL",
        "--retry",
        "2",
        "--connect-timeout",
        "15",
        "--max-time",
        "180",
        "-o",
    ])
    .arg(dest)
    .arg(url);
    let dl_out = proc::run(&mut dl, DOWNLOAD_TIMEOUT)
        .map_err(|_| "下载更新超时，请检查网络或代理设置后重试".to_string())?;
    if !dl_out.status.success() {
        return Err("下载更新失败，请检查网络后重试或前往下载页手动安装".to_string());
    }
    Ok(())
}

pub fn check(proxy_url: &str) -> Result<Option<UpdateInfo>, String> {
    let mut cmd = curl_command(proxy_url)?;
    cmd.args([
        "-fsSL",
        "--max-time",
        "10",
        "-H",
        "Accept: application/vnd.github+json",
        "-H",
        "User-Agent: agy-manager",
        RELEASES_API_URL,
    ]);
    let output = proc::run(&mut cmd, CHECK_TIMEOUT)
        .map_err(|_| "检查更新连接超时，请稍后再试".to_string())?;
    if !output.status.success() {
        return Err("检查更新失败，请检查网络或代理设置".to_string());
    }
    Ok(release::parse_release(
        env!("CARGO_PKG_VERSION"),
        std::env::consts::OS,
        std::env::consts::ARCH,
        &output.stdout,
    ))
}

impl Updater {
    fn acquire_busy(&self) -> Result<BusyGuard<'_>, String> {
        let mut busy = self.busy.lock().unwrap_or_else(|p| p.into_inner());
        if *busy {
            return Err("正在准备更新，请稍候".to_string());
        }
        *busy = true;
        Ok(BusyGuard { flag: &self.busy })
    }

    pub fn prepare(&self, info: UpdateInfo, proxy_url: &str) -> Result<String, String> {
        let _busy = self.acquire_busy()?;
        if let Some(existing) = self
            .staged
            .lock()
            .unwrap_or_else(|p| p.into_inner())
            .as_ref()
        {
            if existing.version == info.version && existing.payload_path.exists() {
                return Ok(existing.version.clone());
            }
        }

        let download_url = info
            .download_url
            .filter(|u| u.starts_with("https://"))
            .ok_or_else(|| "当前版本未提供自动更新包，请点击「更新内容」手动下载".to_string())?;
        let target = updater_ops::current_install_target()?;
        let parent_dir = target
            .parent()
            .ok_or_else(|| "无法确定应用安装目录".to_string())?;
        ensure_writable_dir(parent_dir)?;

        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_millis())
            .unwrap_or(0);
        let stage_dir = std::env::temp_dir()
            .join(format!("agy-manager-update-{}-{stamp}", std::process::id()));
        fs::create_dir_all(&stage_dir)
            .map_err(|_| "无法创建临时更新目录，请检查磁盘空间".to_string())?;
        let mut guard = StageDirGuard(Some(stage_dir.clone()));

        let payload_path =
            updater_ops::finalize_download(&stage_dir, info.sha256.as_deref(), |dest| {
                download_to(proxy_url, &download_url, dest)
            })?;
        let staged = StagedUpdate {
            version: info.version.clone(),
            stage_dir,
            payload_path,
        };
        let previous = self
            .staged
            .lock()
            .unwrap_or_else(|p| p.into_inner())
            .replace(staged);
        guard.disarm();
        if let Some(old) = previous {
            let _ = fs::remove_dir_all(old.stage_dir);
        }
        Ok(info.version)
    }

    pub fn spawn_apply(&self) -> Result<(), String> {
        let staged = self
            .staged
            .lock()
            .unwrap_or_else(|p| p.into_inner())
            .take()
            .ok_or_else(|| "更新包尚未准备好，请重新点击更新".to_string())?;
        if !staged.payload_path.exists() {
            let _ = fs::remove_dir_all(&staged.stage_dir);
            return Err("暂存的更新包已失效，请重新下载更新".to_string());
        }
        let target = match updater_ops::current_install_target() {
            Ok(path) => path,
            Err(err) => {
                *self.staged.lock().unwrap_or_else(|p| p.into_inner()) = Some(staged);
                return Err(err);
            }
        };
        if let Some(parent) = target.parent() {
            if let Err(err) = ensure_writable_dir(parent) {
                *self.staged.lock().unwrap_or_else(|p| p.into_inner()) = Some(staged);
                return Err(err);
            }
        }

        let mut cmd = updater_ops::build_apply_command(
            std::process::id(),
            &staged.payload_path,
            &target,
            &staged.stage_dir,
            true,
        );
        cmd.spawn().map_err(|_| {
            *self.staged.lock().unwrap_or_else(|p| p.into_inner()) = Some(staged);
            "无法启动更新替换程序，请前往下载页手动安装".to_string()
        })?;
        Ok(())
    }

    pub fn cleanup(&self) {
        if let Some(staged) = self.staged.lock().unwrap_or_else(|p| p.into_inner()).take() {
            let _ = fs::remove_dir_all(staged.stage_dir);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    struct TempDir(PathBuf);

    impl TempDir {
        fn new(tag: &str) -> Self {
            let stamp = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .map(|d| d.as_nanos())
                .unwrap_or(0);
            let path = std::env::temp_dir()
                .join(format!("agy-updater-test-{tag}-{}-{stamp}", std::process::id()));
            fs::create_dir_all(&path).unwrap();
            Self(path)
        }

        fn path(&self) -> &Path {
            &self.0
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn verifies_sha256_in_pure_rust() {
        let tmp = TempDir::new("sha256");
        let file = tmp.path().join("payload.bin");
        fs::write(&file, b"abc").unwrap();
        updater_ops::verify_sha256(
            &file,
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )
        .expect("matching digest passes");
        assert!(updater_ops::verify_sha256(&file, &"0".repeat(64)).is_err());
    }

    #[cfg(not(windows))]
    #[test]
    fn resolves_installed_bundle_and_rejects_non_bundle_exe() {
        let tmp = TempDir::new("bundle");
        let bundle = tmp.path().join("Agy 管家.app");
        let exe = bundle.join("Contents/MacOS/agy-manager");
        fs::create_dir_all(exe.parent().unwrap()).unwrap();
        fs::write(&exe, b"bin").unwrap();

        assert_eq!(updater_ops::bundle_from_exe(&exe).unwrap(), bundle);
        assert!(updater_ops::bundle_from_exe(Path::new("/tmp/target/debug/agy-manager")).is_err());
    }

    #[cfg(not(windows))]
    #[test]
    fn apply_script_replaces_target_bundle_and_cleans_backup_and_stage() {
        let tmp = TempDir::new("apply");
        let stage_dir = tmp.path().join("stage");
        let staged_app = stage_dir.join("Agy 管家.app");
        let target_app = tmp.path().join("Agy 管家.app");

        fs::create_dir_all(staged_app.join("Contents/MacOS")).unwrap();
        fs::write(staged_app.join("Contents/MacOS/agy-manager"), b"v1.0.2").unwrap();
        fs::create_dir_all(target_app.join("Contents/MacOS")).unwrap();
        fs::write(target_app.join("Contents/MacOS/agy-manager"), b"v1.0.1").unwrap();

        let status =
            updater_ops::build_apply_command(999_999, &staged_app, &target_app, &stage_dir, false)
                .status()
                .unwrap();
        assert!(status.success());
        assert_eq!(
            fs::read(target_app.join("Contents/MacOS/agy-manager")).unwrap(),
            b"v1.0.2"
        );
        assert!(!stage_dir.exists());
        assert!(!tmp.path().join("Agy 管家.app.updating-bak").exists());
    }

    #[cfg(not(windows))]
    #[test]
    fn apply_script_rolls_back_target_when_staged_bundle_is_missing() {
        let tmp = TempDir::new("rollback");
        let stage_dir = tmp.path().join("stage");
        let missing_staged = stage_dir.join("Agy 管家.app");
        let target_app = tmp.path().join("Agy 管家.app");

        fs::create_dir_all(&stage_dir).unwrap();
        fs::create_dir_all(target_app.join("Contents/MacOS")).unwrap();
        fs::write(target_app.join("Contents/MacOS/agy-manager"), b"v1.0.1").unwrap();

        let status = updater_ops::build_apply_command(
            999_999,
            &missing_staged,
            &target_app,
            &stage_dir,
            false,
        )
        .status()
        .unwrap();
        assert!(!status.success());
        assert_eq!(
            fs::read(target_app.join("Contents/MacOS/agy-manager")).unwrap(),
            b"v1.0.1"
        );
    }
}
