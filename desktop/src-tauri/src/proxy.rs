//! Proxy URL validation, normalization, and child-process environment injection.

// [INPUT]
// - core::run_json_within (POS: Python 核心调用)
// - pty::open, size (POS: 伪终端子进程)
// - shell_env::get, EnvMap (POS: 登录 shell 环境)
// [OUTPUT]
// - normalize_and_validate / apply_proxy_env / env_with_proxy: 代理地址校验规范化与环境变量注入
// - online_env: 登录环境加上核心的代理设置要求加入的变量，供应用自己联网时使用
// [POS] 网络代理支持。校验规范化代理地址，给某个会话单独指定的代理注入大小写 HTTP/HTTPS/ALL 代理变量与
//       本地回环 NO_PROXY 排除规则；应用自己联网（检查更新）时的代理由核心的设置决定，与终端共用同一份。

use crate::core;
use crate::shell_env::{self, EnvMap};
use serde_json::Value;
use std::net::Ipv6Addr;
use std::time::Duration;

/// Looking for a proxy to use may try a few local ports, one after the other.
const ENV_TIMEOUT: Duration = Duration::from_secs(15);

const SUPPORTED_SCHEMES: [&str; 4] = ["http", "https", "socks5", "socks5h"];
const PROXY_ENV_KEYS: [&str; 6] = [
    "HTTP_PROXY",
    "http_proxy",
    "HTTPS_PROXY",
    "https_proxy",
    "ALL_PROXY",
    "all_proxy",
];
const LOOPBACK_HOSTS: [&str; 3] = ["127.0.0.1", "localhost", "::1"];

fn validate_port(raw: &str) -> Result<(), String> {
    if raw.is_empty() || !raw.bytes().all(|b| b.is_ascii_digit()) {
        return Err("代理端口必须是 1 到 65535 之间的数字".to_string());
    }
    let port: u16 = raw
        .parse()
        .map_err(|_| "代理端口必须是 1 到 65535 之间的数字".to_string())?;
    if port == 0 {
        return Err("代理端口必须是 1 到 65535 之间的数字".to_string());
    }
    Ok(())
}

fn validate_authority(authority: &str, require_port: bool) -> Result<(), String> {
    if authority.is_empty() {
        return Err("代理地址缺少主机和端口，例如 http://127.0.0.1:7890".to_string());
    }
    if authority.contains('\\') {
        return Err("代理地址格式有误，不能包含反斜杠".to_string());
    }
    let hostport = match authority.rsplit_once('@') {
        Some((userinfo, rest)) => {
            if userinfo.is_empty() {
                return Err("代理认证信息不能为空".to_string());
            }
            if userinfo.contains('@') {
                return Err("代理账号或密码中的 @ 请改写为 %40".to_string());
            }
            rest
        }
        None => authority,
    };
    if hostport.is_empty() {
        return Err("代理地址缺少主机和端口，例如 http://127.0.0.1:7890".to_string());
    }
    if let Some(rest) = hostport.strip_prefix('[') {
        let Some((ipv6, after)) = rest.split_once(']') else {
            return Err("IPv6 代理地址格式有误，例如 http://[::1]:7890".to_string());
        };
        if ipv6.parse::<Ipv6Addr>().is_err() {
            return Err("IPv6 代理地址无效，例如 http://[::1]:7890".to_string());
        }
        if after.is_empty() {
            return if require_port {
                Err("请填写代理端口，例如 [::1]:7890".to_string())
            } else {
                Ok(())
            };
        }
        let Some(port) = after.strip_prefix(':') else {
            return Err("代理地址格式有误，例如 http://[::1]:7890".to_string());
        };
        return validate_port(port);
    }
    match hostport.rsplit_once(':') {
        Some((host, port)) => {
            if host.is_empty() {
                return Err("代理地址缺少主机名，例如 127.0.0.1:7890".to_string());
            }
            if host.contains(':') {
                return Err("IPv6 地址请用方括号包裹，例如 [::1]:7890".to_string());
            }
            validate_port(port)
        }
        None => {
            if require_port {
                Err("请填写代理端口，例如 127.0.0.1:7890".to_string())
            } else {
                Ok(())
            }
        }
    }
}

pub fn normalize_and_validate(raw: &str) -> Result<String, String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Ok(String::new());
    }
    if trimmed
        .chars()
        .any(|ch| ch.is_whitespace() || ch.is_control())
    {
        return Err("代理地址不能包含空格或换行".to_string());
    }
    if let Some((raw_scheme, rest)) = trimmed.split_once("://") {
        let scheme = raw_scheme.to_ascii_lowercase();
        if !SUPPORTED_SCHEMES.contains(&scheme.as_str()) {
            return Err("仅支持 http、https、socks5 或 socks5h 代理".to_string());
        }
        let authority = rest.strip_suffix('/').unwrap_or(rest);
        if authority.contains('/') || authority.contains('?') || authority.contains('#') {
            return Err("代理地址请只填写协议、主机和端口，例如 http://127.0.0.1:7890".to_string());
        }
        validate_authority(authority, false)?;
        return Ok(format!("{scheme}://{authority}"));
    }
    if trimmed.contains('/') || trimmed.contains('?') || trimmed.contains('#') {
        return Err("代理地址格式有误，例如 http://127.0.0.1:7890 或 127.0.0.1:7890".to_string());
    }
    validate_authority(trimmed, true)?;
    Ok(format!("http://{trimmed}"))
}

fn merged_no_proxy(env: &EnvMap) -> String {
    let mut entries: Vec<String> = Vec::new();
    for key in ["NO_PROXY", "no_proxy"] {
        if let Some(value) = env.get(key) {
            for item in value.split(',').map(str::trim).filter(|s| !s.is_empty()) {
                if !entries
                    .iter()
                    .any(|existing| existing.eq_ignore_ascii_case(item))
                {
                    entries.push(item.to_string());
                }
            }
        }
    }
    for host in LOOPBACK_HOSTS {
        if !entries
            .iter()
            .any(|existing| existing.eq_ignore_ascii_case(host))
        {
            entries.push(host.to_string());
        }
    }
    entries.join(",")
}

pub fn apply_proxy_env(env: &mut EnvMap, raw_proxy: &str) -> Result<(), String> {
    let normalized = normalize_and_validate(raw_proxy)?;
    if normalized.is_empty() {
        return Ok(());
    }
    for key in PROXY_ENV_KEYS {
        env.insert(key.to_string(), normalized.clone());
    }
    let no_proxy = merged_no_proxy(env);
    env.insert("NO_PROXY".to_string(), no_proxy.clone());
    env.insert("no_proxy".to_string(), no_proxy);
    Ok(())
}

pub fn env_with_proxy(base: &EnvMap, raw_proxy: &str) -> Result<EnvMap, String> {
    let mut env = base.clone();
    apply_proxy_env(&mut env, raw_proxy)?;
    Ok(env)
}

/// `base` with the variables in the core's `{"env": {...}}` answer added; anything that is not a
/// text variable is ignored.
fn with_core_variables(mut base: EnvMap, answer: &Value) -> EnvMap {
    if let Some(added) = answer.get("env").and_then(Value::as_object) {
        for (key, value) in added {
            if let Some(text) = value.as_str() {
                base.insert(key.clone(), text.to_string());
            }
        }
    }
    base
}

/// The login environment with the proxy variables the user's proxy setting calls for. A core that
/// cannot answer leaves the environment as it is: going online without the setting beats not
/// going online.
pub fn online_env() -> EnvMap {
    let base = shell_env::get().clone();
    match core::run_json_within(&["proxy", "env"], ENV_TIMEOUT) {
        Ok(answer) => with_core_variables(base, &answer),
        Err(_) => base,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalizes_valid_proxy_inputs() {
        assert_eq!(normalize_and_validate("").unwrap(), "");
        assert_eq!(normalize_and_validate("  ").unwrap(), "");
        assert_eq!(
            normalize_and_validate("127.0.0.1:7890").unwrap(),
            "http://127.0.0.1:7890"
        );
        assert_eq!(
            normalize_and_validate("SOCKS5://127.0.0.1:1080/").unwrap(),
            "socks5://127.0.0.1:1080"
        );
        assert_eq!(
            normalize_and_validate("socks5h://user:pass@127.0.0.1:1080").unwrap(),
            "socks5h://user:pass@127.0.0.1:1080"
        );
        assert_eq!(
            normalize_and_validate("[::1]:7890").unwrap(),
            "http://[::1]:7890"
        );
        assert_eq!(
            normalize_and_validate("https://proxy.example.com").unwrap(),
            "https://proxy.example.com"
        );
        assert_eq!(
            normalize_and_validate("http://user%40mail:pass@127.0.0.1:7890").unwrap(),
            "http://user%40mail:pass@127.0.0.1:7890"
        );
    }

    #[test]
    fn rejects_invalid_proxy_inputs() {
        assert!(normalize_and_validate("ftp://127.0.0.1:7890").is_err());
        assert!(normalize_and_validate("127.0.0.1").is_err());
        assert!(normalize_and_validate("127.0.0.1:0").is_err());
        assert!(normalize_and_validate("127.0.0.1:99999").is_err());
        assert!(normalize_and_validate(":7890").is_err());
        assert!(normalize_and_validate("http://127.0.0.1:7890/path").is_err());
        assert!(normalize_and_validate("http://127.0.0.1:7890 extra").is_err());
        assert!(normalize_and_validate("http://user@mail:pass@127.0.0.1:7890").is_err());
        assert!(normalize_and_validate("http://127.0.0.1\\bad:7890").is_err());
    }

    #[test]
    fn injects_all_proxy_vars_and_preserves_loopback_exclusions() {
        let base = EnvMap::from([
            ("PATH".to_string(), "/usr/bin".to_string()),
            ("NO_PROXY".to_string(), "*.corp.local,localhost".to_string()),
        ]);
        let env = env_with_proxy(&base, "socks5://127.0.0.1:7890").unwrap();
        for key in PROXY_ENV_KEYS {
            assert_eq!(env[key], "socks5://127.0.0.1:7890");
        }
        assert_eq!(env["NO_PROXY"], "*.corp.local,localhost,127.0.0.1,::1");
        assert_eq!(env["no_proxy"], "*.corp.local,localhost,127.0.0.1,::1");
    }

    #[test]
    fn empty_proxy_leaves_existing_environment_untouched() {
        let base = EnvMap::from([(
            "HTTPS_PROXY".to_string(),
            "http://10.0.0.1:8080".to_string(),
        )]);
        let env = env_with_proxy(&base, "").unwrap();
        assert_eq!(env, base);
    }

    #[test]
    fn the_cores_variables_are_added_over_the_environment() {
        let base = EnvMap::from([
            ("PATH".to_string(), "/usr/bin".to_string()),
            ("NO_PROXY".to_string(), "old".to_string()),
        ]);
        let answer = serde_json::json!({
            "env": { "HTTPS_PROXY": "http://127.0.0.1:7890", "NO_PROXY": "old,127.0.0.1" }
        });
        let env = with_core_variables(base, &answer);
        assert_eq!(env["PATH"], "/usr/bin");
        assert_eq!(env["HTTPS_PROXY"], "http://127.0.0.1:7890");
        assert_eq!(env["NO_PROXY"], "old,127.0.0.1");
    }

    #[test]
    fn an_answer_without_variables_leaves_the_environment_as_it_is() {
        let base = EnvMap::from([(
            "HTTPS_PROXY".to_string(),
            "http://10.0.0.1:8080".to_string(),
        )]);
        for answer in [
            serde_json::json!({ "env": {} }),
            serde_json::json!({}),
            serde_json::json!({ "env": ["HTTPS_PROXY"] }),
            serde_json::json!({ "env": { "HTTPS_PROXY": 7 } }),
        ] {
            assert_eq!(with_core_variables(base.clone(), &answer), base);
        }
    }

    // The child is `/bin/sh`, which exists only on POSIX; the environment handed to it is built and
    // checked on every platform by `injects_all_proxy_vars_and_preserves_loopback_exclusions`.
    #[cfg(unix)]
    #[test]
    fn pty_child_inherits_injected_proxy_and_loopback_exclusions() {
        use std::io::Read;
        use std::path::Path;

        let base = EnvMap::from([
            ("TERM".to_string(), "xterm-256color".to_string()),
            ("PATH".to_string(), "/usr/bin:/bin".to_string()),
        ]);
        let env = env_with_proxy(&base, "socks5h://127.0.0.1:1080").unwrap();
        let args = [
            "-c".to_string(),
            "printf '%s|%s|%s|%s' \"$HTTP_PROXY\" \"$HTTPS_PROXY\" \"$ALL_PROXY\" \"$NO_PROXY\""
                .to_string(),
        ];
        let mut pty = crate::pty::open(
            Path::new("/bin/sh"),
            &args,
            &env,
            Path::new("/tmp"),
            crate::pty::size(100, 30),
        )
        .expect("opens pty");
        let mut output = Vec::new();
        let _ = pty.reader.read_to_end(&mut output);
        let code = pty.child.wait().expect("waits").exit_code();
        assert_eq!(code, 0);
        assert_eq!(
            String::from_utf8_lossy(&output),
            "socks5h://127.0.0.1:1080|socks5h://127.0.0.1:1080|socks5h://127.0.0.1:1080|127.0.0.1,localhost,::1"
        );
    }
}
