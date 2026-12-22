//! Pure GitHub Releases metadata parsing and semver comparison for updates.

// [INPUT] 无项目内依赖
// [OUTPUT]
// - UpdateInfo / parse_release / is_newer_version: 最新版本解析与架构安装包匹配
// [POS] 发布元数据解析。把 GitHub Releases API 响应解析为目标架构安装包信息、SHA-256 校验值与发布说明。

use serde::{Deserialize, Serialize};
use serde_json::Value;

/// Longest release description handed to the update prompt, counted in characters.
const MAX_NOTES_CHARS: usize = 4000;
const RELEASE_TAG_URL: &str = "https://github.com/lyleway/agy-tools/releases/tag/";

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct UpdateInfo {
    pub version: String,
    pub url: String,
    pub download_url: Option<String>,
    pub sha256: Option<String>,
    /// What the release changes, as written in its description; shown in the update prompt.
    pub notes: Option<String>,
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

/// The release description, trimmed. The API's `body` is nullable, so a missing, null, blank or
/// non-text `body` all mean there are no notes; a long one is cut with a trailing `…`.
fn extract_notes(root: &Value) -> Option<String> {
    let body = root.get("body")?.as_str()?.trim();
    if body.is_empty() {
        return None;
    }
    let mut chars = body.chars();
    let mut notes: String = chars.by_ref().take(MAX_NOTES_CHARS).collect();
    if chars.next().is_some() {
        notes.push('…');
    }
    Some(notes)
}

fn extract_sha256(asset: &Value) -> Option<String> {
    let raw = asset.get("digest")?.as_str()?.trim();
    let hex = raw.strip_prefix("sha256:")?;
    if hex.len() == 64 && hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        Some(hex.to_ascii_lowercase())
    } else {
        None
    }
}

pub fn parse_release(
    current_version: &str,
    os: &str,
    arch: &str,
    bytes: &[u8],
) -> Option<UpdateInfo> {
    let root: Value = serde_json::from_slice(bytes).ok()?;
    if root.get("draft").and_then(Value::as_bool) == Some(true)
        || root.get("prerelease").and_then(Value::as_bool) == Some(true)
    {
        return None;
    }
    let tag = root.get("tag_name").and_then(Value::as_str)?.trim();
    let html_url = root.get("html_url").and_then(Value::as_str)?.trim();
    let version = tag.trim_start_matches(['v', 'V']).trim();
    if version.is_empty() || !html_url.starts_with("https://") {
        return None;
    }
    if !is_newer_version(current_version, version) {
        return None;
    }

    let wanted_asset = expected_asset_name(os, arch);
    let mut download_url = None;
    let mut sha256 = None;
    if let (Some(target_name), Some(assets)) = (wanted_asset, root.get("assets")?.as_array()) {
        for asset in assets {
            let name = asset.get("name").and_then(Value::as_str).unwrap_or("");
            if name == target_name {
                if let Some(url) = asset
                    .get("browser_download_url")
                    .and_then(Value::as_str)
                    .map(str::trim)
                    .filter(|u| u.starts_with("https://"))
                {
                    download_url = Some(url.to_string());
                    sha256 = extract_sha256(asset);
                }
                break;
            }
        }
    }

    Some(UpdateInfo {
        version: version.to_string(),
        url: html_url.to_string(),
        download_url,
        sha256,
        notes: extract_notes(&root),
    })
}

/// An update found from where the release page redirects, when the API cannot be asked.
///
/// Without the API response there is no asset digest or notes, so only the release page is
/// offered for a manual download; the app never downloads an unverified package from this.
pub fn release_page_update(current_version: &str, final_url: &str) -> Option<UpdateInfo> {
    let path = final_url
        .trim()
        .split(['?', '#'])
        .next()
        .unwrap_or("")
        .trim_end_matches('/');
    let tag = path.strip_prefix(RELEASE_TAG_URL)?;
    if tag.is_empty() || tag.contains('/') {
        return None;
    }
    let version = tag.trim_start_matches(['v', 'V']);
    if version.is_empty() || !is_newer_version(current_version, version) {
        return None;
    }
    Some(UpdateInfo {
        version: version.to_string(),
        url: format!("{RELEASE_TAG_URL}{tag}"),
        download_url: None,
        sha256: None,
        notes: None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_release_json(tag: &str, include_assets: bool) -> Vec<u8> {
        let assets = if include_assets {
            serde_json::json!([
                {
                    "name": "Agy-Manager-macOS-arm64.tar.gz",
                    "browser_download_url": "https://github.com/lyleway/agy-tools/releases/download/v1.0.2/Agy-Manager-macOS-arm64.tar.gz",
                    "digest": "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
                },
                {
                    "name": "Agy-Manager-macOS-x64.tar.gz",
                    "browser_download_url": "https://github.com/lyleway/agy-tools/releases/download/v1.0.2/Agy-Manager-macOS-x64.tar.gz"
                },
                {
                    "name": "Agy-Manager-Windows-x64-setup.exe",
                    "browser_download_url": "https://github.com/lyleway/agy-tools/releases/download/v1.0.2/Agy-Manager-Windows-x64-setup.exe",
                    "digest": "sha256:fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210"
                }
            ])
        } else {
            serde_json::json!([])
        };
        serde_json::to_vec(&serde_json::json!({
            "tag_name": tag,
            "html_url": format!("https://github.com/lyleway/agy-tools/releases/tag/{tag}"),
            "draft": false,
            "prerelease": false,
            "assets": assets
        }))
        .unwrap()
    }

    #[test]
    fn selects_architecture_asset_and_sha256_for_newer_release() {
        let arm = parse_release(
            "1.0.1",
            "macos",
            "aarch64",
            &sample_release_json("v1.0.2", true),
        )
        .expect("should detect update for arm64");
        assert_eq!(arm.version, "1.0.2");
        assert_eq!(
            arm.download_url.as_deref(),
            Some("https://github.com/lyleway/agy-tools/releases/download/v1.0.2/Agy-Manager-macOS-arm64.tar.gz")
        );
        assert_eq!(
            arm.sha256.as_deref(),
            Some("0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")
        );

        let x64 = parse_release(
            "1.0.1",
            "macos",
            "x86_64",
            &sample_release_json("v1.0.2", true),
        )
        .expect("should detect update for x64");
        assert_eq!(
            x64.download_url.as_deref(),
            Some("https://github.com/lyleway/agy-tools/releases/download/v1.0.2/Agy-Manager-macOS-x64.tar.gz")
        );
        assert_eq!(x64.sha256, None);

        let win = parse_release(
            "1.0.1",
            "windows",
            "x86_64",
            &sample_release_json("v1.0.2", true),
        )
        .expect("should detect update for windows x64");
        assert_eq!(
            win.download_url.as_deref(),
            Some("https://github.com/lyleway/agy-tools/releases/download/v1.0.2/Agy-Manager-Windows-x64-setup.exe")
        );
        assert_eq!(
            win.sha256.as_deref(),
            Some("fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210")
        );
    }

    #[test]
    fn ignores_same_or_older_releases_and_missing_assets_still_surface_url() {
        assert_eq!(
            parse_release(
                "1.0.2",
                "macos",
                "aarch64",
                &sample_release_json("v1.0.2", true)
            ),
            None
        );
        assert_eq!(
            parse_release(
                "1.1.0",
                "macos",
                "aarch64",
                &sample_release_json("v1.0.2", true)
            ),
            None
        );
        let no_asset = parse_release(
            "1.0.1",
            "macos",
            "aarch64",
            &sample_release_json("v1.0.2", false),
        )
        .expect("missing asset still yields release url fallback");
        assert_eq!(no_asset.download_url, None);
    }

    /// The notes `parse_release` finds when the sample release's `body` is `body`.
    fn notes_for_body(body: Value) -> Option<String> {
        let mut root: Value = serde_json::from_slice(&sample_release_json("v1.0.2", true)).unwrap();
        root["body"] = body;
        let bytes = serde_json::to_vec(&root).unwrap();
        parse_release("1.0.1", "macos", "aarch64", &bytes)
            .expect("newer release")
            .notes
    }

    #[test]
    fn carries_the_trimmed_release_description_as_notes() {
        let body = serde_json::json!("\r\n### What's new\r\n- Faster refresh\r\n\r\n");
        assert_eq!(
            notes_for_body(body).as_deref(),
            Some("### What's new\r\n- Faster refresh")
        );
    }

    #[test]
    fn has_no_notes_without_a_usable_description() {
        // The API's `body` is nullable: a release published without a description has null.
        for body in [
            Value::Null,
            serde_json::json!(" \r\n\t "),
            serde_json::json!(42),
        ] {
            assert_eq!(notes_for_body(body), None);
        }
        let sample = sample_release_json("v1.0.2", true);
        let release = parse_release("1.0.1", "macos", "aarch64", &sample).expect("newer release");
        assert_eq!(release.notes, None);
    }

    #[test]
    fn a_release_page_redirect_names_the_version_and_page_but_offers_no_unverified_download() {
        let found = release_page_update(
            "1.2.0",
            "https://github.com/lyleway/agy-tools/releases/tag/v1.2.1/?from=redirect\n",
        )
        .expect("newer release from the release page");
        assert_eq!(
            found,
            UpdateInfo {
                version: "1.2.1".to_string(),
                url: "https://github.com/lyleway/agy-tools/releases/tag/v1.2.1".to_string(),
                download_url: None,
                sha256: None,
                notes: None,
            }
        );
    }

    #[test]
    fn the_release_page_fallback_ignores_same_older_and_foreign_urls() {
        assert_eq!(
            release_page_update(
                "1.2.0",
                "https://github.com/lyleway/agy-tools/releases/tag/v1.2.0"
            ),
            None
        );
        assert_eq!(
            release_page_update(
                "1.2.0",
                "https://github.com/lyleway/agy-tools/releases/tag/v1.1.9"
            ),
            None
        );
        assert_eq!(
            release_page_update(
                "1.2.0",
                "https://github.com/someone/else/releases/tag/v9.0.0"
            ),
            None
        );
        assert_eq!(
            release_page_update(
                "1.2.0",
                "https://github.com/lyleway/agy-tools/releases/tag/v1.2.0/extra"
            ),
            None
        );
    }

    #[test]
    fn cuts_a_long_description_between_characters_and_marks_the_cut() {
        let limit = "更".repeat(MAX_NOTES_CHARS);
        let at_limit = notes_for_body(serde_json::json!(limit));
        assert_eq!(at_limit.as_deref(), Some(limit.as_str()));

        let over_limit = notes_for_body(serde_json::json!(format!("{limit}更")));
        assert_eq!(over_limit, Some(format!("{limit}…")));
    }
}
