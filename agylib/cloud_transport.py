"""HTTP transport (Keep-Alive TLS pool / OS curl) for Cloud Code & OAuth requests.

[INPUT]
- agylib.cloud_oauth (POS: 运行时 OAuth 客户端发现与指纹缓存)
[OUTPUT]
- HttpResponse / HttpPost / default_http_post / _curl_post
- extract_oauth_clients_from_binary / remember_working_oauth_client / resolve_oauth_clients
[POS] Cloud Code HTTP 传输。默认通过原生 Keep-Alive HTTPS 连接池复用 TLS 会话，
      SOCKS/HTTPS 代理回退到系统 `curl`。
"""

from __future__ import annotations

import base64
import contextlib
import http.client
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from agylib.cloud_oauth import (
    extract_oauth_clients_from_binary,
    remember_working_oauth_client,
    resolve_oauth_clients,
)

__all__ = [
    "DEFAULT_TIMEOUT_SECONDS",
    "HttpPost",
    "HttpResponse",
    "_curl_post",
    "_find_curl",
    "default_http_post",
    "extract_oauth_clients_from_binary",
    "remember_working_oauth_client",
    "resolve_oauth_clients",
]

DEFAULT_TIMEOUT_SECONDS = 15.0
_MAX_IDLE_PER_HOST = 8
_EXTRA_CA_BUNDLES = (
    "/etc/ssl/cert.pem",
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/tls/certs/ca-bundle.crt",
)


@dataclass(frozen=True)
class HttpResponse:
    """Raw HTTP status code and response payload."""

    status: int
    body: bytes


HttpPost = Callable[[str, Mapping[str, str], bytes, float], HttpResponse]

_POOL_LOCK = threading.Lock()
_IDLE_CONNS: dict[tuple[str, str, int, str], list[http.client.HTTPConnection]] = defaultdict(list)


def _find_curl() -> str:
    if sys.platform == "darwin" and Path("/usr/bin/curl").is_file():
        return "/usr/bin/curl"
    name = "curl.exe" if sys.platform == "win32" else "curl"
    return shutil.which(name) or name


@cache
def _ssl_context() -> ssl.SSLContext:
    for env_var in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"):
        candidate = os.environ.get(env_var, "").strip()
        if candidate and Path(candidate).is_file():
            return ssl.create_default_context(cafile=candidate)
    ctx = ssl.create_default_context()
    defaults = ssl.get_default_verify_paths()
    if (
        sys.platform != "win32"
        and not defaults.cafile
        and not defaults.capath
        and len(ctx.get_ca_certs()) == 0
    ):
        for bundle in _EXTRA_CA_BUNDLES:
            if Path(bundle).is_file():
                return ssl.create_default_context(cafile=bundle)
    return ctx


def _resolve_proxy(parsed_url: urllib.parse.SplitResult) -> str:
    scheme = parsed_url.scheme.lower()
    host = parsed_url.hostname or ""
    if host and urllib.request.proxy_bypass(host):
        return ""
    proxies = urllib.request.getproxies()
    return (proxies.get(scheme) or proxies.get("all") or "").strip()


def _borrow_connection(
    key: tuple[str, str, int, str],
    host: str,
    port: int,
    proxy_url: str,
    timeout: float,
) -> tuple[http.client.HTTPConnection, bool]:
    with _POOL_LOCK:
        bucket = _IDLE_CONNS.get(key)
        if bucket:
            conn = bucket.pop()
            conn.timeout = timeout
            if conn.sock is not None:
                conn.sock.settimeout(timeout)
            return conn, True

    scheme = key[0]
    if proxy_url:
        proxy = urllib.parse.urlsplit(proxy_url)
        p_host = proxy.hostname or ""
        p_port = proxy.port or (443 if proxy.scheme == "https" else 80)
        tunnel_headers: dict[str, str] = {}
        if proxy.username is not None:
            raw_user = urllib.parse.unquote(proxy.username)
            raw_pass = urllib.parse.unquote(proxy.password or "")
            creds = base64.b64encode(f"{raw_user}:{raw_pass}".encode()).decode("ascii")
            tunnel_headers["Proxy-Authorization"] = f"Basic {creds}"
        tunnel_conn: http.client.HTTPConnection = (
            http.client.HTTPSConnection(p_host, p_port, timeout=timeout, context=_ssl_context())
            if scheme == "https"
            else http.client.HTTPConnection(p_host, p_port, timeout=timeout)
        )
        if scheme == "https":
            tunnel_conn.set_tunnel(host, port, headers=tunnel_headers or None)
        return tunnel_conn, False

    if scheme == "https":
        return (
            http.client.HTTPSConnection(host, port, timeout=timeout, context=_ssl_context()),
            False,
        )
    return http.client.HTTPConnection(host, port, timeout=timeout), False


def _return_connection(
    key: tuple[str, str, int, str], conn: http.client.HTTPConnection
) -> None:
    if conn.sock is None:
        conn.close()
        return
    with _POOL_LOCK:
        bucket = _IDLE_CONNS[key]
        if len(bucket) < _MAX_IDLE_PER_HOST:
            bucket.append(conn)
            return
    conn.close()


def _pooled_http_post(
    parsed: urllib.parse.SplitResult,
    proxy_url: str,
    headers: Mapping[str, str],
    body: bytes,
    timeout: float,
) -> HttpResponse:
    scheme = parsed.scheme.lower()
    host = parsed.hostname or ""
    port = parsed.port or (443 if scheme == "https" else 80)
    target = parsed.path or "/"
    if parsed.query:
        target = f"{target}?{parsed.query}"
    req_headers = {"Connection": "keep-alive", **headers}
    key = (scheme, host, port, proxy_url)

    for attempt in range(2):
        conn, reused = _borrow_connection(key, host, port, proxy_url, timeout)
        try:
            conn.request("POST", target, body=body, headers=req_headers)
            resp = conn.getresponse()
            raw = resp.read()
            status = int(resp.status)
            will_close = resp.will_close
        except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError) as exc:
            with contextlib.suppress(OSError):
                conn.close()
            if reused and attempt == 0:
                continue
            raise OSError(str(exc)) from exc
        except TimeoutError:
            with contextlib.suppress(OSError):
                conn.close()
            raise
        except (http.client.HTTPException, ssl.SSLError, OSError) as exc:
            with contextlib.suppress(OSError):
                conn.close()
            if "timed out" in str(exc).lower():
                raise TimeoutError(str(exc)) from exc
            raise OSError(str(exc)) from exc

        if will_close:
            conn.close()
        else:
            _return_connection(key, conn)
        return HttpResponse(status, raw)
    raise OSError("connection pool retry exhausted")


def _curl_post(
    url: str, headers: Mapping[str, str], body: bytes, timeout: float
) -> HttpResponse:
    curl_bin = _find_curl()
    with tempfile.TemporaryDirectory(prefix="agy-http-") as tmp:
        folder = Path(tmp)
        header_file = folder / "headers"
        header_file.write_text(
            "".join(f"{name}: {value}\n" for name, value in headers.items()),
            encoding="utf-8",
        )
        with contextlib.suppress(OSError):
            header_file.chmod(0o600)
        body_file = folder / "body"
        connect_timeout = str(min(10, max(2, int(timeout))))
        max_time = str(max(2, int(timeout)))
        proc = subprocess.run(
            [
                curl_bin,
                "-sS",
                "--connect-timeout",
                connect_timeout,
                "--max-time",
                max_time,
                "-X",
                "POST",
                "-H",
                f"@{header_file}",
                "--data-binary",
                "@-",
                "-o",
                str(body_file),
                "-w",
                "%{http_code}",
                url,
            ],
            input=body,
            capture_output=True,
            timeout=timeout + 2.0,
            check=False,
        )
        if proc.returncode == 28:
            raise TimeoutError(proc.stderr.decode(errors="replace").strip() or "curl timed out")
        stdout_code = proc.stdout.decode(errors="replace").strip()
        if proc.returncode != 0 or not stdout_code.isdigit():
            raise OSError(
                proc.stderr.decode(errors="replace").strip() or f"curl exit {proc.returncode}"
            )
        resp_body = body_file.read_bytes() if body_file.is_file() else b""
        return HttpResponse(int(stdout_code), resp_body)


def default_http_post(
    url: str, headers: Mapping[str, str], body: bytes, timeout: float = DEFAULT_TIMEOUT_SECONDS
) -> HttpResponse:
    """POST bytes via native TLS Keep-Alive pool, falling back to `curl` for SOCKS/HTTPS proxies."""
    parsed = urllib.parse.urlsplit(url)
    proxy_url = _resolve_proxy(parsed)
    proxy_scheme = urllib.parse.urlsplit(proxy_url).scheme.lower() if proxy_url else ""
    if proxy_scheme and (proxy_scheme.startswith("socks") or proxy_scheme == "https"):
        return _curl_post(url, headers, body, timeout)
    if parsed.scheme.lower() == "http" and proxy_url:
        return _curl_post(url, headers, body, timeout)
    return _pooled_http_post(parsed, proxy_url, headers, body, timeout)
