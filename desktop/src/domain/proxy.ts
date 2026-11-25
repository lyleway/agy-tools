/**
 * Proxy address validation, normalization, and credential-safe formatting.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - parseProxyInput / maskProxyCredentials / proxyLabel: 代理格式校验、凭据脱敏与展示短标签
 * [POS] 网络代理规则。校验与规范化代理地址，并在展示前自动剥离账密。
 */

const SUPPORTED_SCHEMES = new Set(['http', 'https', 'socks5', 'socks5h']);

export type ProxyValidation =
  | { ok: true; value: string }
  | { ok: false; error: string };

function validatePort(raw: string): string | null {
  if (!/^\d+$/.test(raw)) return '代理端口必须是 1 到 65535 之间的数字';
  const port = Number(raw);
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    return '代理端口必须是 1 到 65535 之间的数字';
  }
  return null;
}

function isValidIpv6(inner: string): boolean {
  try {
    const parsed = new URL(`http://[${inner}]`);
    return parsed.hostname.startsWith('[') && parsed.hostname.endsWith(']');
  } catch {
    return false;
  }
}

function validateAuthority(authority: string, requirePort: boolean): string | null {
  if (authority === '') return '代理地址缺少主机和端口，例如 http://127.0.0.1:7890';
  if (authority.includes('\\')) return '代理地址格式有误，不能包含反斜杠';
  const atIndex = authority.lastIndexOf('@');
  let hostport = authority;
  if (atIndex !== -1) {
    const userinfo = authority.slice(0, atIndex);
    if (userinfo === '') return '代理认证信息不能为空';
    if (userinfo.includes('@')) return '代理账号或密码中的 @ 请改写为 %40';
    hostport = authority.slice(atIndex + 1);
  }
  if (hostport === '') return '代理地址缺少主机和端口，例如 http://127.0.0.1:7890';

  if (hostport.startsWith('[')) {
    const closeIndex = hostport.indexOf(']');
    if (closeIndex === -1) return 'IPv6 代理地址格式有误，例如 http://[::1]:7890';
    const ipv6 = hostport.slice(1, closeIndex);
    if (!isValidIpv6(ipv6)) return 'IPv6 代理地址无效，例如 http://[::1]:7890';
    const after = hostport.slice(closeIndex + 1);
    if (after === '') {
      return requirePort ? '请填写代理端口，例如 [::1]:7890' : null;
    }
    if (!after.startsWith(':')) return '代理地址格式有误，例如 http://[::1]:7890';
    return validatePort(after.slice(1));
  }

  const colonIndex = hostport.lastIndexOf(':');
  if (colonIndex === -1) {
    return requirePort ? '请填写代理端口，例如 127.0.0.1:7890' : null;
  }
  const host = hostport.slice(0, colonIndex);
  if (host === '') return '代理地址缺少主机名，例如 127.0.0.1:7890';
  if (host.includes(':')) return 'IPv6 地址请用方括号包裹，例如 [::1]:7890';
  return validatePort(hostport.slice(colonIndex + 1));
}

export function parseProxyInput(raw: string): ProxyValidation {
  const trimmed = raw.trim();
  if (trimmed === '') return { ok: true, value: '' };
  if (/[\s\p{Cc}]/u.test(trimmed)) {
    return { ok: false, error: '代理地址不能包含空格或换行' };
  }
  const schemeSep = trimmed.indexOf('://');
  if (schemeSep !== -1) {
    const scheme = trimmed.slice(0, schemeSep).toLowerCase();
    if (!SUPPORTED_SCHEMES.has(scheme)) {
      return { ok: false, error: '仅支持 http、https、socks5 或 socks5h 代理' };
    }
    const rest = trimmed.slice(schemeSep + 3);
    const authority = rest.endsWith('/') ? rest.slice(0, -1) : rest;
    if (/[/?#]/.test(authority)) {
      return { ok: false, error: '代理地址请只填写协议、主机和端口，例如 http://127.0.0.1:7890' };
    }
    const problem = validateAuthority(authority, false);
    if (problem !== null) return { ok: false, error: problem };
    return { ok: true, value: `${scheme}://${authority}` };
  }
  if (/[/?#]/.test(trimmed)) {
    return { ok: false, error: '代理地址格式有误，例如 http://127.0.0.1:7890 或 127.0.0.1:7890' };
  }
  const problem = validateAuthority(trimmed, true);
  if (problem !== null) return { ok: false, error: problem };
  return { ok: true, value: `http://${trimmed}` };
}

/** Removes any embedded `user:pass@` before rendering a proxy address in UI labels/tooltips. */
export function maskProxyCredentials(proxy: string): string {
  const trimmed = proxy.trim();
  if (trimmed === '') return '';
  const sep = trimmed.indexOf('://');
  if (sep === -1) {
    const at = trimmed.lastIndexOf('@');
    return at === -1 ? trimmed : trimmed.slice(at + 1);
  }
  const scheme = trimmed.slice(0, sep);
  const authority = trimmed.slice(sep + 3);
  const at = authority.lastIndexOf('@');
  return `${scheme}://${at === -1 ? authority : authority.slice(at + 1)}`;
}

/** Compact proxy display label: strips credentials and omits the default `http://` prefix. */
export function proxyLabel(proxy: string): string {
  const masked = maskProxyCredentials(proxy);
  return masked.startsWith('http://') ? masked.slice('http://'.length) : masked;
}
