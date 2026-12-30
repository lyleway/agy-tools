//! Pure GitHub Releases update manifest parsing and semver comparison.

// [INPUT] 无项目内依赖
// [OUTPUT]
// - UpdateInfo / parse_manifest: 最新版本、发布页地址、安装包地址与 SHA-256
// - is_valid_sha256 / is_newer_version / release_page_url: 校验值与版本比较
// [POS] 发布元数据解析。解析最新 Release 的 latest.json 清单，校验版本号、HTTPS 安装包地址与 SHA-256。

use serde::{Deserialize, Serialize};
use serde_json::Value;

const RELEASE_TAG_URL: &str = "https://github.com/lyleway/agy-tools/releases/tag/";

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct UpdateInfo {
    pub version: String,
    pub url: String,
    pub download_url: String,
    pub sha256: String,
}

fn expected_asset_name(os: &str, arch: &str) -> Option<&'static str> {
    match (os, arch) {
        ("macos", "aarch64") => Some("Agy-Manager-macOS-arm64.tar.gz"),
        ("macos", "x86_64") => Some("Agy-Manager-macOS-x64.tar.gz"),
        ("windows", "x86_64") => Some("Agy-Manager-Windows-x64-setup.exe"),
        ("windows", "aarch64") => Some("Agy-Manager-Windows-arm64-setup.exe"),
        _ => None,
    }
}

fn parse_semver(raw: &str) -> Option<(u64, u64, u64)> {
    let trimmed = raw.trim().trim_start_matches(['v', 'V']);
    let core = trimmed.split('-').next()?;
    let parts: Vec<&str> = core.split('.').collect();
    if parts.len() < 2 || parts.len() > 3 {
        return None;
    }
    let major = parts[0].parse::<u64>().ok()?;
    let minor = parts[1].parse::<u64>().ok()?;
    let patch = if parts.len() == 3 {
        parts[2].parse::<u64>().ok()?
    } else {
        0
    };
    Some((major, minor, patch))
}

pub fn is_newer_version(current: &str, candidate: &str) -> bool {
    match (parse_semver(current), parse_semver(candidate)) {
        (Some(cur), Some(next)) => next > cur,
        _ => false,
    }
}

pub fn is_valid_sha256(value: &str) -> bool {
    value.len() == 64 && value.bytes().all(|byte| byte.is_ascii_hexdigit())
}

pub fn release_page_url(version: &str) -> String {
    format!("{RELEASE_TAG_URL}v{version}")
}

/// Reads the update manifest. `Ok(None)` means the manifest is valid and not newer than the
/// running version; malformed manifests and missing or unverified platform assets are errors.
pub fn parse_manifest(
    current_version: &str,
    os: &str,
    arch: &str,
    bytes: &[u8],
) -> Result<Option<UpdateInfo>, String> {
    let root: Value =
        serde_json::from_slice(bytes).map_err(|_| "更新清单格式无效，请稍后再试".to_string())?;
    let version = root
        .get("version")
        .and_then(Value::as_str)
        .map(|raw| raw.trim().trim_start_matches(['v', 'V']).trim())
        .filter(|version| !version.is_empty() && parse_semver(version).is_some())
        .ok_or_else(|| "更新清单中的版本号无效，请稍后再试".to_string())?;
    if !is_newer_version(current_version, version) {
        return Ok(None);
    }

    let asset_name = expected_asset_name(os, arch)
        .ok_or_else(|| "当前系统架构暂不支持应用内更新".to_string())?;
    let asset = root
        .get("assets")
        .and_then(Value::as_object)
        .and_then(|assets| assets.get(asset_name))
        .ok_or_else(|| "更新清单中没有当前平台的安装包，请稍后再试".to_string())?;
    let download_url = asset
        .get("url")
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|url| url.starts_with("https://"))
        .ok_or_else(|| "更新清单中的安装包地址无效，请稍后再试".to_string())?;
    let sha256 = asset
        .get("sha256")
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|digest| is_valid_sha256(digest))
        .map(str::to_ascii_lowercase)
        .ok_or_else(|| "更新清单中的安装包校验值无效，请稍后再试".to_string())?;

    Ok(Some(UpdateInfo {
        version: version.to_string(),
        url: release_page_url(version),
        download_url: download_url.to_string(),
        sha256,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    const ARM_SHA: &str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
    const X64_SHA: &str = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";
    const WIN_SHA: &str = "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210";

    fn sample_manifest(version: &str) -> Vec<u8> {
        serde_json::to_vec(&serde_json::json!({
            "version": version,
            "assets": {
                "Agy-Manager-macOS-arm64.tar.gz": {
                    "url": format!("https://github.com/lyleway/agy-tools/releases/download/v{version}/Agy-Manager-macOS-arm64.tar.gz"),
                    "sha256": ARM_SHA
                },
                "Agy-Manager-macOS-x64.tar.gz": {
                    "url": format!("https://github.com/lyleway/agy-tools/releases/download/v{version}/Agy-Manager-macOS-x64.tar.gz"),
                    "sha256": X64_SHA
                },
                "Agy-Manager-Windows-x64-setup.exe": {
                    "url": format!("https://github.com/lyleway/agy-tools/releases/download/v{version}/Agy-Manager-Windows-x64-setup.exe"),
                    "sha256": WIN_SHA
                }
            }
        }))
        .unwrap()
    }

    #[test]
    fn selects_architecture_asset_and_sha256_for_newer_release() {
        let bytes = sample_manifest("1.2.3");
        let arm = parse_manifest("1.2.2", "macos", "aarch64", &bytes)
            .expect("valid manifest")
            .expect("should detect update for arm64");
        assert_eq!(
            arm,
            UpdateInfo {
                version: "1.2.3".to_string(),
                url: "https://github.com/lyleway/agy-tools/releases/tag/v1.2.3".to_string(),
                download_url: "https://github.com/lyleway/agy-tools/releases/download/v1.2.3/Agy-Manager-macOS-arm64.tar.gz".to_string(),
                sha256: ARM_SHA.to_string(),
            }
        );

        let x64 = parse_manifest("1.2.2", "macos", "x86_64", &bytes)
            .expect("valid manifest")
            .expect("should detect update for x64");
        assert_eq!(
            x64.download_url,
            "https://github.com/lyleway/agy-tools/releases/download/v1.2.3/Agy-Manager-macOS-x64.tar.gz"
        );
        assert_eq!(x64.sha256, X64_SHA);

        let win = parse_manifest("1.2.2", "windows", "x86_64", &bytes)
            .expect("valid manifest")
            .expect("should detect update for windows x64");
        assert_eq!(
            win.download_url,
            "https://github.com/lyleway/agy-tools/releases/download/v1.2.3/Agy-Manager-Windows-x64-setup.exe"
        );
        assert_eq!(win.sha256, WIN_SHA);
    }

    #[test]
    fn normalizes_an_uppercase_digest_and_a_prefixed_version() {
        let bytes = serde_json::to_vec(&serde_json::json!({
            "version": "v1.2.3",
            "assets": {
                "Agy-Manager-macOS-arm64.tar.gz": {
                    "url": "https://github.com/lyleway/agy-tools/releases/download/v1.2.3/Agy-Manager-macOS-arm64.tar.gz",
                    "sha256": ARM_SHA.to_uppercase()
                }
            }
        }))
        .unwrap();
        let found = parse_manifest("1.2.2", "macos", "aarch64", &bytes)
            .expect("valid manifest")
            .expect("newer version");
        assert_eq!(found.version, "1.2.3");
        assert_eq!(found.sha256, ARM_SHA);
    }

    #[test]
    fn ignores_same_or_older_releases() {
        assert_eq!(
            parse_manifest("1.2.3", "macos", "aarch64", &sample_manifest("1.2.3")),
            Ok(None)
        );
        assert_eq!(
            parse_manifest("1.3.0", "macos", "aarch64", &sample_manifest("1.2.3")),
            Ok(None)
        );
    }

    #[test]
    fn rejects_malformed_manifests_and_missing_or_unverified_assets() {
        assert!(parse_manifest("1.2.2", "macos", "aarch64", b"<html>404</html>").is_err());

        let mut missing_version =
            serde_json::from_slice::<Value>(&sample_manifest("1.2.3")).unwrap();
        missing_version.as_object_mut().unwrap().remove("version");
        let bytes = serde_json::to_vec(&missing_version).unwrap();
        assert!(parse_manifest("1.2.2", "macos", "aarch64", &bytes).is_err());

        let mut missing_asset = serde_json::from_slice::<Value>(&sample_manifest("1.2.3")).unwrap();
        missing_asset["assets"]
            .as_object_mut()
            .unwrap()
            .remove("Agy-Manager-macOS-arm64.tar.gz");
        let bytes = serde_json::to_vec(&missing_asset).unwrap();
        assert!(parse_manifest("1.2.2", "macos", "aarch64", &bytes).is_err());

        let mut insecure_url = serde_json::from_slice::<Value>(&sample_manifest("1.2.3")).unwrap();
        insecure_url["assets"]["Agy-Manager-macOS-arm64.tar.gz"]["url"] =
            serde_json::json!("http://example.test/update.tar.gz");
        let bytes = serde_json::to_vec(&insecure_url).unwrap();
        assert!(parse_manifest("1.2.2", "macos", "aarch64", &bytes).is_err());

        for sha in [
            Value::Null,
            serde_json::json!("abc"),
            serde_json::json!("z".repeat(64)),
        ] {
            let mut bad_sha = serde_json::from_slice::<Value>(&sample_manifest("1.2.3")).unwrap();
            bad_sha["assets"]["Agy-Manager-macOS-arm64.tar.gz"]["sha256"] = sha;
            let bytes = serde_json::to_vec(&bad_sha).unwrap();
            assert!(parse_manifest("1.2.2", "macos", "aarch64", &bytes).is_err());
        }

        assert!(parse_manifest("1.2.2", "linux", "x86_64", &sample_manifest("1.2.3")).is_err());
    }

    #[test]
    fn builds_the_release_page_url_from_the_version() {
        assert_eq!(
            release_page_url("1.2.3"),
            "https://github.com/lyleway/agy-tools/releases/tag/v1.2.3"
        );
    }
}
