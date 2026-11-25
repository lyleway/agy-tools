"""HTTP transport (loopback urllib / OS curl) and runtime OAuth client resolution.

[INPUT]
- agylib.paths::AGY_BIN (POS: 本地 agy 可执行文件定位)
[OUTPUT]
- HttpResponse / HttpPost / default_http_post / resolve_oauth_clients
[POS] Cloud Code HTTP 传输与运行时 OAuth 客户端发现。避免在源码硬编码凭据，从环境或本地 `agy` 读取。
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from agylib.paths import AGY_BIN

DEFAULT_TIMEOUT_SECONDS = 15.0
_CLIENT_ID_PATTERN = re.compile(rb"[0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com")
_CLIENT_SECRET_PATTERN = re.compile(rb"GOCSPX-[A-Za-z0-9_-]{28}")


@dataclass(frozen=True)
class HttpResponse:
    """Raw HTTP status code and response payload."""

    status: int
    body: bytes


HttpPost = Callable[[str, Mapping[str, str], bytes, float], HttpResponse]


def _find_curl() -> str:
    if sys.platform == "darwin" and Path("/usr/bin/curl").is_file():
        return "/usr/bin/curl"
    name = "curl.exe" if sys.platform == "win32" else "curl"
    return shutil.which(name) or name


def _has_socks_proxy() -> bool:
    for key in ("ALL_PROXY", "all_proxy", "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        if os.environ.get(key, "").lower().startswith("socks"):
            return True
    return False


def _urllib_post(
    url: str, headers: Mapping[str, str], body: bytes, timeout: float
) -> HttpResponse:
    req = urllib.request.Request(url, data=body, method="POST")
    for name, value in headers.items():
        req.add_header(name, value)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return HttpResponse(int(resp.status), resp.read())
    except urllib.error.HTTPError as exc:
        return HttpResponse(int(exc.code), exc.read())
    except (OSError, ValueError) as exc:
        if "timed out" in str(exc).lower():
            raise TimeoutError(str(exc)) from exc
        raise OSError(str(exc)) from exc


def default_http_post(
    url: str, headers: Mapping[str, str], body: bytes, timeout: float = DEFAULT_TIMEOUT_SECONDS
) -> HttpResponse:
    """POST bytes via stdlib on loopback HTTP and OS `curl` for TLS and SOCKS proxy support."""
    if url.startswith("http://") and not _has_socks_proxy():
        return _urllib_post(url, headers, body, timeout)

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


def _env_oauth_clients() -> tuple[tuple[str, str], ...]:
    if raw_list := os.environ.get("AGY_OAUTH_CLIENTS", "").strip():
        with contextlib.suppress(ValueError):
            parsed: object = json.loads(raw_list)
            if isinstance(parsed, list):
                pairs: list[tuple[str, str]] = []
                for item in parsed:
                    if isinstance(item, list | tuple) and len(item) == 2:
                        cid, sec = str(item[0]).strip(), str(item[1]).strip()
                        if cid and sec:
                            pairs.append((cid, sec))
                if pairs:
                    return tuple(pairs)
    cid = os.environ.get("AGY_OAUTH_CLIENT_ID", "").strip()
    sec = os.environ.get("AGY_OAUTH_CLIENT_SECRET", "").strip()
    return ((cid, sec),) if cid and sec else ()


@cache
def _extract_from_binary(path_str: str, mtime_ns: int) -> tuple[tuple[str, str], ...]:
    del mtime_ns
    try:
        data = Path(path_str).read_bytes()
    except OSError:
        return ()
    ids = list(dict.fromkeys(m.decode("ascii") for m in _CLIENT_ID_PATTERN.findall(data)))
    secrets = list(dict.fromkeys(m.decode("ascii") for m in _CLIENT_SECRET_PATTERN.findall(data)))
    return tuple((cid, sec) for cid in ids for sec in secrets)


def extract_oauth_clients_from_binary(binary: Path) -> tuple[tuple[str, str], ...]:
    """Read paired desktop OAuth client strings bundled inside the local `agy` binary."""
    try:
        stat = binary.stat()
    except OSError:
        return ()
    if not binary.is_file():
        return ()
    return _extract_from_binary(str(binary.resolve()), int(stat.st_mtime_ns))


def resolve_oauth_clients(agy_bin: Path | None = None) -> tuple[tuple[str, str], ...]:
    """Resolve OAuth client credentials from env overrides or the installed `agy` binary."""
    if from_env := _env_oauth_clients():
        return from_env
    candidates: list[Path] = []
    if agy_bin is not None:
        candidates.append(agy_bin)
    candidates.append(AGY_BIN)
    if which := shutil.which("agy"):
        candidates.append(Path(which))
    for candidate in candidates:
        if extracted := extract_oauth_clients_from_binary(candidate):
            return extracted
    return ()
