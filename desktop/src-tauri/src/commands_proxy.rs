//! What the window can ask about the network proxy: how it stands and how it is changed.
//!
//! The setting lives in the core, so the terminal and the window go through the same proxy.
//! Failures are plain sentences for the user.

// [INPUT]
// - commands::blocking (POS: 窗口命令)
// - core::run_json_within (POS: Python 核心调用)
// - proxy::normalize_and_validate (POS: 网络代理支持)
// [OUTPUT]
// - proxy_status: 代理设置、此刻实际会用的代理、它是否有响应
// - proxy_set: 切换自动识别 / 手动指定 / 不使用
// - proxy_bypass: 替换不走代理的地址名单
// [POS] 网络代理的窗口命令。把代理的查看与修改转交核心的 `proxy` 命令；手动指定的地址先在这里
//       校验规范化，任何会等待进程的工作都不占主线程。

use crate::commands::blocking;
use crate::core;
use crate::proxy::normalize_and_validate;
use serde_json::Value;
use std::time::Duration;

/// Telling whether a proxy answers may try a few local ports first.
const PROXY_TIMEOUT: Duration = Duration::from_secs(20);

/// The core command for `mode`; `url` matters to the manual mode only.
fn set_args(mode: &str, url: &str) -> Result<Vec<String>, String> {
    match mode {
        "auto" | "off" => Ok(vec!["proxy".to_string(), mode.to_string()]),
        "manual" => {
            let address = normalize_and_validate(url)?;
            if address.is_empty() {
                return Err("请填写代理地址，例如 http://127.0.0.1:7890".to_string());
            }
            Ok(vec!["proxy".to_string(), "manual".to_string(), address])
        }
        _ => Err("没有这种代理方式".to_string()),
    }
}

/// The hosts go as one value after `--` so that none is taken for an option; an empty list
/// clears the names.
fn bypass_args(hosts: &[String]) -> Vec<String> {
    vec![
        "proxy".to_string(),
        "bypass".to_string(),
        "--".to_string(),
        hosts.join(","),
    ]
}

fn ask(args: Vec<String>) -> Result<Value, String> {
    let refs: Vec<&str> = args.iter().map(String::as_str).collect();
    core::run_json_within(&refs, PROXY_TIMEOUT)
}

#[tauri::command]
pub async fn proxy_status() -> Result<Value, String> {
    blocking(|| ask(vec!["proxy".to_string(), "status".to_string()])).await
}

#[tauri::command]
pub async fn proxy_set(mode: String, url: String) -> Result<Value, String> {
    blocking(move || ask(set_args(&mode, &url)?)).await
}

#[tauri::command]
pub async fn proxy_bypass(hosts: Vec<String>) -> Result<Value, String> {
    blocking(move || ask(bypass_args(&hosts))).await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn auto_and_off_take_no_address() {
        assert_eq!(set_args("auto", "ignored").unwrap(), ["proxy", "auto"]);
        assert_eq!(set_args("off", "").unwrap(), ["proxy", "off"]);
    }

    #[test]
    fn a_manual_address_goes_to_the_core_in_its_canonical_form() {
        assert_eq!(
            set_args("manual", "127.0.0.1:7890").unwrap(),
            ["proxy", "manual", "http://127.0.0.1:7890"]
        );
    }

    #[test]
    fn a_manual_proxy_needs_a_good_address() {
        assert!(set_args("manual", "")
            .unwrap_err()
            .contains("请填写代理地址"));
        assert!(set_args("manual", "  ").is_err());
        assert!(set_args("manual", "ftp://example.com:21").is_err());
    }

    #[test]
    fn an_unknown_mode_is_refused() {
        assert!(set_args("tun", "").is_err());
    }

    #[test]
    fn the_hosts_are_one_value_that_cannot_be_taken_for_an_option() {
        assert_eq!(
            bypass_args(&[".corp.com".to_string(), "-odd".to_string()]),
            ["proxy", "bypass", "--", ".corp.com,-odd"]
        );
        assert_eq!(bypass_args(&[]), ["proxy", "bypass", "--", ""]);
    }
}
