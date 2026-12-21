"""Proxy addresses: what a person may type, and the one form the rest of the code works with.

[INPUT]
- agylib.errors::UserFacingError (POS: 面向用户的错误)
[OUTPUT]
- normalize: 校验并规范化一个代理地址
- mask: 去掉地址里的账号密码，供显示
- host_port: 取出地址的主机与端口
[POS] 代理地址规则。与桌面端对同一份输入给出同样的结论：只接受 http、https、socks5、socks5h，
      只含协议、主机与端口（可带账号密码），缺协议时按 http 补全。
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from agylib.errors import UserFacingError

SCHEMES = ("http", "https", "socks5", "socks5h")

_EXAMPLE = "http://127.0.0.1:7890"
_BAD_PORT = "代理端口必须是 1 到 65535 之间的数字"
_DEFAULT_PORTS = {"http": 80, "https": 443, "socks5": 1080, "socks5h": 1080}


def normalize(raw: str) -> str:
    """The canonical `scheme://[user:password@]host[:port]` for `raw`; "" for blank input."""
    text = raw.strip()
    if not text:
        return ""
    if any(ch.isspace() or not ch.isprintable() for ch in text):
        raise UserFacingError("代理地址不能包含空格或换行")
    scheme, has_scheme, rest = text.partition("://")
    if has_scheme:
        scheme = scheme.lower()
        if scheme not in SCHEMES:
            raise UserFacingError("仅支持 http、https、socks5 或 socks5h 代理")
        authority = rest.removesuffix("/")
        if any(ch in authority for ch in "/?#"):
            raise UserFacingError(f"代理地址请只填写协议、主机和端口，例如 {_EXAMPLE}")
        _check_authority(authority, require_port=False)
        return f"{scheme}://{authority}"
    if any(ch in text for ch in "/?#"):
        raise UserFacingError(f"代理地址格式有误，例如 {_EXAMPLE} 或 127.0.0.1:7890")
    _check_authority(text, require_port=True)
    return f"http://{text}"


def mask(url: str) -> str:
    """`url` without the user name and password, which are for the proxy and nobody else.

    Also safe for an address nobody checked (one found in the environment).
    """
    scheme, has_scheme, rest = url.partition("://")
    authority, slash, tail = (rest if has_scheme else scheme).partition("/")
    visible = f"{authority.rpartition('@')[2]}{slash}{tail}"
    return f"{scheme}://{visible}" if has_scheme else visible


def host_port(url: str) -> tuple[str, int] | None:
    """Where the proxy at `url` listens; None when `url` names no host."""
    parts = urlsplit(url if "://" in url else f"http://{url}")
    try:
        port = parts.port or _DEFAULT_PORTS.get(parts.scheme)
    except ValueError:
        return None
    return (parts.hostname, port) if parts.hostname and port else None


def _check_authority(authority: str, *, require_port: bool) -> None:
    if not authority:
        raise UserFacingError(f"代理地址缺少主机和端口，例如 {_EXAMPLE}")
    if "\\" in authority:
        raise UserFacingError("代理地址格式有误，不能包含反斜杠")
    userinfo, has_userinfo, hostport = authority.rpartition("@")
    if has_userinfo:
        if not userinfo:
            raise UserFacingError("代理认证信息不能为空")
        if "@" in userinfo:
            raise UserFacingError("代理账号或密码中的 @ 请改写为 %40")
    if not hostport:
        raise UserFacingError(f"代理地址缺少主机和端口，例如 {_EXAMPLE}")
    if hostport.startswith("["):
        _check_ipv6(hostport[1:], require_port=require_port)
        return
    host, has_port, port = hostport.rpartition(":")
    if not has_port:
        if require_port:
            raise UserFacingError("请填写代理端口，例如 127.0.0.1:7890")
        return
    if not host:
        raise UserFacingError("代理地址缺少主机名，例如 127.0.0.1:7890")
    if ":" in host:
        raise UserFacingError("IPv6 地址请用方括号包裹，例如 [::1]:7890")
    _check_port(port)


def _check_ipv6(after_bracket: str, *, require_port: bool) -> None:
    address, closed, rest = after_bracket.partition("]")
    if not closed:
        raise UserFacingError("IPv6 代理地址格式有误，例如 http://[::1]:7890")
    try:
        ipaddress.IPv6Address(address)
    except ValueError:
        raise UserFacingError("IPv6 代理地址无效，例如 http://[::1]:7890") from None
    if not rest:
        if require_port:
            raise UserFacingError("请填写代理端口，例如 [::1]:7890")
        return
    if not rest.startswith(":"):
        raise UserFacingError("代理地址格式有误，例如 http://[::1]:7890")
    _check_port(rest[1:])


def _check_port(port: str) -> None:
    if not (port.isascii() and port.isdigit() and 1 <= int(port) <= 65535):
        raise UserFacingError(_BAD_PORT)
